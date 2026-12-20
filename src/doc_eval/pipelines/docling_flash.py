"""Pipeline B: Layout-aware parsing (Docling or pdfplumber Markdown fallback) + gemini-2.5-flash."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, List, Optional, Tuple

import pdfplumber
from google import genai
from google.genai import types

from openai import OpenAI

from doc_eval.pipelines.base import (
    BasePipeline,
    EXTRACTION_SYSTEM_PROMPT,
    OPENROUTER_BASE_URL,
    OPENROUTER_TEXT_MODEL,
    call_with_backoff,
    openrouter_key,
)
from doc_eval.schemas import InvoiceExtraction


def _table_to_markdown(table: List[List[Optional[str]]]) -> str:
    cleaned_rows = [
        [("" if cell is None else str(cell).replace("\n", " ").strip()) for cell in row]
        for row in table
        if any(cell is not None and str(cell).strip() for cell in row)
    ]
    if not cleaned_rows:
        return ""
    header = "| " + " | ".join(cleaned_rows[0]) + " |"
    sep = "| " + " | ".join(["---"] * len(cleaned_rows[0])) + " |"
    body = ["| " + " | ".join(r) + " |" for r in cleaned_rows[1:]]
    return "\n".join([header, sep, *body])


def _extract_layout_markdown(pdf_path: Path) -> Tuple[str, str]:
    try:
        from docling.document_converter import DocumentConverter  # type: ignore

        converter = DocumentConverter()
        result = converter.convert(str(pdf_path))
        md = result.document.export_to_markdown()
        return md.strip(), "docling"
    except ImportError:
        pass

    parts: List[str] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for idx, page in enumerate(pdf.pages, start=1):
            parts.append(f"## Page {idx}")
            text = (page.extract_text(layout=True) or "").strip()
            if text:
                parts.append(text)
            tables = page.extract_tables() or []
            for t_idx, table in enumerate(tables, start=1):
                md_tbl = _table_to_markdown(table)
                if md_tbl:
                    parts.append(f"### Table {t_idx}\n{md_tbl}")
    return "\n\n".join(parts).strip(), "pdfplumber-layout"


class DoclingFlashPipeline(BasePipeline):
    name = "docling_flash"
    default_model = "gemini-2.5-flash"
    paradigm = "Layout-Aware Parser + Fast LLM"

    def __init__(self, model_id: Optional[str] = None) -> None:
        if not model_id and openrouter_key() and not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            model_id = os.environ.get("DOC_EVAL_DOCLING_MODEL") or OPENROUTER_TEXT_MODEL
        super().__init__(model_id)

    def has_live_credentials(self) -> bool:
        return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or openrouter_key())

    def _parse_document_sync(self, pdf_path: Path) -> Tuple[str, str, int]:
        md, backend = _extract_layout_markdown(pdf_path)
        return md, backend, len(md)

    def _call_live_model_sync(
        self,
        parsed_payload: Any,
        repair_error: Optional[str] = None,
        previous_raw: Optional[str] = None,
    ) -> Tuple[str, int, int]:
        if openrouter_key() and not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
            client = OpenAI(base_url=OPENROUTER_BASE_URL, api_key=openrouter_key(), timeout=60.0, max_retries=0)
            schema_json = json.dumps(InvoiceExtraction.model_json_schema(), indent=2)
            prompt = f"Extract invoice JSON matching this schema:\n{schema_json}\n\nLayout-preserved document:\n{parsed_payload}"
            if repair_error:
                prompt += f"\n\nPrevious JSON failed validation:\n{repair_error}\nPrevious:\n{previous_raw}\nReturn fixed JSON only."
            resp = call_with_backoff(lambda: client.chat.completions.create(
                model=self.model_id, temperature=0, response_format={"type": "json_object"},
                messages=[{"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                          {"role": "user", "content": prompt}]))
            content = resp.choices[0].message.content or "{}"
            usage = resp.usage
            return content, int(usage.prompt_tokens if usage else max(1, len(prompt)//4)), int(usage.completion_tokens if usage else max(1, len(content)//4))
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        client = genai.Client(api_key=api_key)
        prompt = (
            f"{EXTRACTION_SYSTEM_PROMPT}\n\n"
            f"Extract structured invoice JSON from this layout-preserved document:\n\n{parsed_payload}"
        )
        if repair_error:
            prompt += (
                f"\n\nPrevious JSON failed validation:\n{repair_error}\n"
                f"Previous output:\n{previous_raw}\nReturn fixed JSON only."
            )

        resp = call_with_backoff(lambda: client.models.generate_content(
            model=self.model_id,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type="application/json",
                response_schema=InvoiceExtraction,
            ),
        ))
        text = resp.text or json.dumps({})
        usage = getattr(resp, "usage_metadata", None)
        in_tok = int(getattr(usage, "prompt_token_count", 0) or max(1, len(prompt) // 4))
        out_tok = int(getattr(usage, "candidates_token_count", 0) or max(1, len(text) // 4))
        return text, in_tok, out_tok
