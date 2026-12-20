"""Pipeline D: Open-weights Vision Language Model via Together or Groq."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from openai import OpenAI

from doc_eval.pipelines.base import (
    BasePipeline,
    EXTRACTION_SYSTEM_PROMPT,
    OPENROUTER_BASE_URL,
    OPENROUTER_VISION_MODEL,
    call_with_backoff,
    openrouter_key,
)
from doc_eval.pipelines.native_vlm import render_pdf_to_png_bytes
from doc_eval.schemas import InvoiceExtraction


class OpenVLMPipeline(BasePipeline):
    name = "open_vlm"
    default_model = "Qwen/Qwen2.5-VL-72B-Instruct"
    paradigm = "Open-Weights Vision Baseline"

    def __init__(self, model_id: Optional[str] = None) -> None:
        env_model = os.environ.get("DOC_EVAL_OPEN_VLM_MODEL")
        if not model_id and not env_model and openrouter_key() and not (os.environ.get("TOGETHER_API_KEY") or os.environ.get("GROQ_API_KEY")):
            env_model = OPENROUTER_VISION_MODEL
        if not model_id and not env_model and os.environ.get("GROQ_API_KEY") and not os.environ.get("TOGETHER_API_KEY"):
            env_model = "meta-llama/llama-4-scout-17b-16e-instruct"
        super().__init__(model_id or env_model or self.default_model)

    def _resolve_provider(self) -> Tuple[str, str]:
        if openrouter_key() and not (os.environ.get("TOGETHER_API_KEY") or os.environ.get("GROQ_API_KEY")):
            return OPENROUTER_BASE_URL, openrouter_key() or ""
        pref = os.environ.get("DOC_EVAL_OPEN_VLM_PROVIDER", "").lower()
        together_key = os.environ.get("TOGETHER_API_KEY")
        groq_key = os.environ.get("GROQ_API_KEY")
        if pref == "groq" or (groq_key and not together_key):
            return "https://api.groq.com/openai/v1", groq_key or ""
        return "https://api.together.xyz/v1", together_key or ""

    def has_live_credentials(self) -> bool:
        return bool(os.environ.get("TOGETHER_API_KEY") or os.environ.get("GROQ_API_KEY") or openrouter_key())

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
        base_url, api_key = self._resolve_provider()
        client = OpenAI(base_url=base_url, api_key=api_key, timeout=90.0, max_retries=0)
        pages: List[bytes] = parsed_payload
        schema_json = json.dumps(InvoiceExtraction.model_json_schema(), indent=2)
        text_prompt = (
            f"Extract the attached invoice image(s) into valid JSON matching this schema:\n{schema_json}\n"
            "Return ONLY a raw JSON object with no markdown fences."
        )
        if repair_error:
            text_prompt += f"\n\nFix validation error:\n{repair_error}\nPrevious:\n{previous_raw}"

        content_parts: List[Dict[str, Any]] = [{"type": "text", "text": text_prompt}]
        for png in pages:
            b64 = base64.b64encode(png).decode("ascii")
            content_parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})

        resp = call_with_backoff(lambda: client.chat.completions.create(
            model=self.model_id,
            temperature=0,
            messages=[
                {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                {"role": "user", "content": content_parts},  # type: ignore[arg-type]
            ],
        ))
        content = resp.choices[0].message.content or "{}"
        usage = resp.usage
        in_tok = int(usage.prompt_tokens) if usage else 1200 * len(pages)
        out_tok = int(usage.completion_tokens) if usage else max(1, len(content) // 4)
        return content, in_tok, out_tok
