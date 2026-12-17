"""Pipeline A: PyMuPDF raw text extraction + gpt-4o-mini structured JSON."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Optional, Tuple

import pymupdf
from openai import OpenAI

from doc_eval.pipelines.base import BasePipeline, EXTRACTION_SYSTEM_PROMPT
from doc_eval.schemas import InvoiceExtraction

_PYMUPDF_LOCK = threading.Lock()


def _extract_pymupdf_text(pdf_path: Path) -> str:
    with _PYMUPDF_LOCK:
        doc = pymupdf.open(str(pdf_path))
        try:
            chunks = [page.get_text("text") for page in doc]
            return "\n--- PAGE BREAK ---\n".join(chunks).strip()
        finally:
            doc.close()


class PyMuPDFMiniPipeline(BasePipeline):
    name = "pymupdf_mini"
    default_model = "gpt-4o-mini"
    paradigm = "Traditional Fast Text + Small LLM"

    def has_live_credentials(self) -> bool:
        return bool(os.environ.get("OPENAI_API_KEY"))

    def _parse_document_sync(self, pdf_path: Path) -> Tuple[str, str, int]:
        text = _extract_pymupdf_text(pdf_path)
        return text, "pymupdf", len(text)

    def _call_live_model_sync(
        self,
        parsed_payload: Any,
        repair_error: Optional[str] = None,
        previous_raw: Optional[str] = None,
    ) -> Tuple[str, int, int]:
        client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
        schema_json = json.dumps(InvoiceExtraction.model_json_schema(), indent=2)
        user_msg = (
            f"Extract invoice JSON matching this schema:\n{schema_json}\n\n"
            f"Document text:\n{parsed_payload}"
        )
        if repair_error:
            user_msg += (
                f"\n\nYour previous JSON failed Pydantic validation:\n{repair_error}\n"
                f"Previous output:\n{previous_raw}\nReturn corrected valid JSON only."
            )

        resp = client.chat.completions.create(
            model=self.model_id,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
        )
        content = resp.choices[0].message.content or "{}"
        usage = resp.usage
        in_tok = int(usage.prompt_tokens) if usage else max(1, len(user_msg) // 4)
        out_tok = int(usage.completion_tokens) if usage else max(1, len(content) // 4)
        return content, in_tok, out_tok
