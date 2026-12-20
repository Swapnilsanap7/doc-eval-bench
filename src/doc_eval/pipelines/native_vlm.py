"""Pipeline C: Direct 200-DPI PNG rendering via pypdfium2 + Native VLM (gemini-2.5-pro / gpt-4o)."""

from __future__ import annotations

import base64
import io
import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pypdfium2 as pdfium
from google import genai
from google.genai import types
from openai import OpenAI

from doc_eval.pipelines.base import (
    BasePipeline,
    EXTRACTION_SYSTEM_PROMPT,
    OPENROUTER_BASE_URL,
    OPENROUTER_VISION_MODEL,
    call_with_backoff,
    openrouter_key,
)
from doc_eval.schemas import InvoiceExtraction

_PDFIUM_LOCK = threading.Lock()


def render_pdf_to_png_bytes(pdf_path: Path, dpi: int = 200) -> List[bytes]:
    with _PDFIUM_LOCK:
        doc = pdfium.PdfDocument(str(pdf_path))
        pages_bytes: List[bytes] = []
        try:
            scale = dpi / 72.0
            for page in doc:
                img = page.render(scale=scale).to_pil().convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                pages_bytes.append(buf.getvalue())
        finally:
            doc.close()
        return pages_bytes


class NativeVLMPipeline(BasePipeline):
    name = "native_vlm"
    default_model = "gemini-2.5-pro"
    paradigm = "Direct Multimodal Vision"

    def __init__(self, model_id: Optional[str] = None) -> None:
        if not model_id and not os.environ.get("DOC_EVAL_NATIVE_VLM_MODEL") and openrouter_key() and not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or os.environ.get("OPENAI_API_KEY")):
            model_id = OPENROUTER_VISION_MODEL
        super().__init__(model_id or os.environ.get("DOC_EVAL_NATIVE_VLM_MODEL") or self.default_model)

    def _use_openrouter(self) -> bool:
        return bool(openrouter_key()) and "/" in self.model_id

    def has_live_credentials(self) -> bool:
        if self._use_openrouter():
            return True
        if self.model_id.startswith("gpt-"):
            return bool(os.environ.get("OPENAI_API_KEY"))
        return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))

    def _parse_document_sync(self, pdf_path: Path) -> Tuple[List[bytes], str, int]:
        pages = render_pdf_to_png_bytes(pdf_path, 200)
        total_bytes = sum(len(p) for p in pages)
        return pages, "pypdfium2-200dpi", total_bytes

    def _call_live_model_sync(
        self,
        parsed_payload: Any,
        repair_error: Optional[str] = None,
        previous_raw: Optional[str] = None,
    ) -> Tuple[str, int, int]:
        pages: List[bytes] = parsed_payload
        if self._use_openrouter() or self.model_id.startswith("gpt-"):
            if self._use_openrouter():
                client = OpenAI(base_url=OPENROUTER_BASE_URL, api_key=openrouter_key(), timeout=90.0, max_retries=0)
            else:
                client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=90.0, max_retries=0)
            schema_json = json.dumps(InvoiceExtraction.model_json_schema(), indent=2)
            text_prompt = f"Extract invoice JSON matching schema:\n{schema_json}"
            if repair_error:
                text_prompt += f"\n\nFix validation error:\n{repair_error}\nPrevious:\n{previous_raw}"
            content_parts: List[Dict[str, Any]] = [{"type": "text", "text": text_prompt}]
            for png in pages:
                b64 = base64.b64encode(png).decode("ascii")
                content_parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})
            resp = call_with_backoff(lambda: client.chat.completions.create(
                model=self.model_id,
                temperature=0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                    {"role": "user", "content": content_parts},  # type: ignore[arg-type]
                ],
            ))
            content = resp.choices[0].message.content or "{}"
            usage = resp.usage
            return content, int(usage.prompt_tokens if usage else 1200), int(usage.completion_tokens if usage else 250)

        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        client = genai.Client(api_key=api_key)
        prompt = f"{EXTRACTION_SYSTEM_PROMPT}\n\nExtract all fields and line items from the attached invoice page(s)."
        if repair_error:
            prompt += f"\n\nPrevious JSON failed validation:\n{repair_error}\nPrevious:\n{previous_raw}\nReturn fixed JSON."
        contents: List[Any] = [prompt]
        for png in pages:
            contents.append(types.Part.from_bytes(data=png, mime_type="image/png"))

        resp = call_with_backoff(lambda: client.models.generate_content(
            model=self.model_id,
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type="application/json",
                response_schema=InvoiceExtraction,
            ),
        ))
        text = resp.text or "{}"
        usage = getattr(resp, "usage_metadata", None)
        in_tok = int(getattr(usage, "prompt_token_count", 0) or 1400 * len(pages))
        out_tok = int(getattr(usage, "candidates_token_count", 0) or max(1, len(text) // 4))
        return text, in_tok, out_tok
