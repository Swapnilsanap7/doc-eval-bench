"""Abstract parser pipeline interface, shared validation/repair, and telemetry."""

from __future__ import annotations

import json
import os
import random
import re
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from dotenv import load_dotenv
from pydantic import ValidationError

from doc_eval.eval.pricing import estimate_cost_usd
from doc_eval.schemas import InvoiceExtraction
from doc_eval.telemetry import get_tracer

# Auto-load local .env and ~/.env safely if present without overriding explicit env vars
load_dotenv(Path.cwd() / ".env", override=False)
load_dotenv(Path.home() / ".env", override=False)

EXTRACTION_SYSTEM_PROMPT = (
    "You are an exact financial document extraction engine. Extract the invoice into strict JSON "
    "matching the provided schema. Normalize invoice_date to ISO-8601 YYYY-MM-DD, currency to a "
    "3-letter ISO-4217 code (e.g., USD, EUR, GBP), and ensure line_items[].line_total reconciles "
    "with subtotal, discount_amount, tax_amount, and grand_total."
)


OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
# Fast, free defaults so anyone with only an OpenRouter key can run live mode.
OPENROUTER_TEXT_MODEL = "liquid/lfm-3-1.7b:free"
OPENROUTER_VISION_MODEL = "nvidia/nemotron-3.5-super-vl:free"


def openrouter_key() -> Optional[str]:
    return os.environ.get("OPENROUTER_API_KEY") or None


def call_with_backoff(fn, *, max_attempts: int = 4, base_delay: float = 2.0):
    """Call fn(), retrying rate limits / transient failures with exponential backoff.

    Retries on HTTP 429/5xx and timeout/connection errors. Other errors
    (bad model, auth, validation) fail fast.
    """
    delay = base_delay
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            status = getattr(exc, "status_code", None)
            text = str(exc).lower()
            retryable = status in (408, 409, 425, 429, 500, 502, 503, 504) or any(
                k in text for k in ("rate limit", "429", "timeout", "timed out", "connection")
            )
            if not retryable or attempt == max_attempts:
                raise
            time.sleep(delay + random.uniform(0, 0.5))
            delay *= 2


@dataclass
class Telemetry:
    pipeline_name: str
    model_id: str
    parser_backend: str
    latency_ms: float
    parse_latency_ms: float
    llm_latency_ms: float
    validate_latency_ms: float
    input_tokens: int
    output_tokens: int
    retry_count: int
    first_pass_valid: bool
    valid_after_retry: bool
    estimated_cost_usd: float
    run_mode: str
    trace_id: str
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ExtractionResult:
    doc_id: str
    prediction: Optional[InvoiceExtraction]
    raw_response: Optional[str]
    extracted_context_chars: int
    telemetry: Telemetry


def strip_json_fences(raw_text: str) -> str:
    """Remove markdown code fences if a model wraps JSON output."""
    text = raw_text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return text


class BasePipeline(ABC):
    """Unified interface implemented by all four document extraction pipelines."""

    name: str
    default_model: str
    paradigm: str

    def __init__(self, model_id: Optional[str] = None) -> None:
        self.model_id = model_id or self.default_model

    @abstractmethod
    def has_live_credentials(self) -> bool:
        """Return True if required provider API keys exist in the environment."""

    @abstractmethod
    def _parse_document_sync(self, pdf_path: Path) -> Tuple[Any, str, int]:
        """Synchronously parse PDF into payload, backend name, and char/byte count."""

    @abstractmethod
    def _call_live_model_sync(
        self,
        parsed_payload: Any,
        repair_error: Optional[str] = None,
        previous_raw: Optional[str] = None,
    ) -> Tuple[str, int, int]:
        """Synchronously call live LLM/VLM provider and return (raw_json_text, input_tokens, output_tokens)."""

    async def _parse_document(self, pdf_path: Path) -> Tuple[Any, str, int]:
        return self._parse_document_sync(pdf_path)

    async def _call_live_model(
        self,
        parsed_payload: Any,
        repair_error: Optional[str] = None,
        previous_raw: Optional[str] = None,
    ) -> Tuple[str, int, int]:
        return self._call_live_model_sync(
            parsed_payload,
            repair_error=repair_error,
            previous_raw=previous_raw,
        )

    def extract_sync(self, pdf_path: Path, doc_id: str, mode: str = "live") -> ExtractionResult:
        """Thread-safe synchronous extraction with OpenTelemetry spans and 1-pass repair retry."""
        tracer = get_tracer("doc_eval.pipeline")
        total_start = time.perf_counter()

        with tracer.start_as_current_span(
            f"pipeline.{self.name}",
            attributes={"doc_id": doc_id, "pipeline": self.name, "mode": mode},
        ) as root_span:
            trace_id = format(root_span.get_span_context().trace_id, "032x")

            parse_start = time.perf_counter()
            with tracer.start_as_current_span("parse_pdf", attributes={"doc_id": doc_id, "pipeline": self.name}):
                parsed_payload, parser_backend, context_size = self._parse_document_sync(pdf_path)
            parse_ms = round((time.perf_counter() - parse_start) * 1000.0, 2)

            llm_start = time.perf_counter()
            raw_response: Optional[str] = None
            input_tokens = 0
            output_tokens = 0
            retry_count = 0
            first_pass_valid = False
            valid_after_retry = False
            prediction: Optional[InvoiceExtraction] = None
            error_msg: Optional[str] = None

            if mode == "offline-sim":
                from doc_eval.pipelines.simulator import simulate_model_response_sync

                with tracer.start_as_current_span("llm_call", attributes={"mode": "offline-sim", "model": self.model_id}):
                    raw_response, input_tokens, output_tokens, sim_delay_ms = simulate_model_response_sync(
                        pipeline_name=self.name,
                        model_id=self.model_id,
                        pdf_path=pdf_path,
                        doc_id=doc_id,
                        parsed_payload=parsed_payload,
                        context_size=context_size,
                    )
                llm_ms = round(sim_delay_ms, 2)
            else:
                if not self.has_live_credentials():
                    raise RuntimeError(
                        f"Missing API key for live pipeline '{self.name}' ({self.model_id}). "
                        f"Add credentials to .env or ~/.env, or run with --mode offline-sim."
                    )
                with tracer.start_as_current_span("llm_call", attributes={"mode": "live", "model": self.model_id}):
                    try:
                        raw_response, input_tokens, output_tokens = self._call_live_model_sync(parsed_payload)
                    except Exception as exc:  # noqa: BLE001
                        error_msg = f"Live model call failed: {exc}"
                llm_ms = round((time.perf_counter() - llm_start) * 1000.0, 2)

            val_start = time.perf_counter()
            with tracer.start_as_current_span("validate_schema", attributes={"doc_id": doc_id}):
                if raw_response is not None and error_msg is None:
                    cleaned = strip_json_fences(raw_response)
                    try:
                        prediction = InvoiceExtraction.model_validate_json(cleaned)
                        first_pass_valid = True
                        valid_after_retry = True
                    except (ValidationError, ValueError, json.JSONDecodeError) as val_err:
                        first_pass_valid = False
                        error_msg = str(val_err)
                        if mode == "live":
                            retry_count = 1
                            retry_start = time.perf_counter()
                            try:
                                repaired_raw, r_in, r_out = self._call_live_model_sync(
                                    parsed_payload,
                                    repair_error=str(val_err),
                                    previous_raw=cleaned,
                                )
                                input_tokens += r_in
                                output_tokens += r_out
                                llm_ms = round(llm_ms + (time.perf_counter() - retry_start) * 1000.0, 2)
                                raw_response = repaired_raw
                                prediction = InvoiceExtraction.model_validate_json(strip_json_fences(repaired_raw))
                                valid_after_retry = True
                                error_msg = None
                            except Exception as retry_exc:  # noqa: BLE001
                                valid_after_retry = False
                                error_msg = f"Repair retry failed: {retry_exc}"
                        elif mode == "offline-sim":
                            valid_after_retry = False

            val_ms = round((time.perf_counter() - val_start) * 1000.0, 2)
            total_ms = (
                round(parse_ms + llm_ms + val_ms, 2)
                if mode == "offline-sim"
                else round((time.perf_counter() - total_start) * 1000.0, 2)
            )
            cost_usd = estimate_cost_usd(self.model_id, input_tokens, output_tokens)

            root_span.set_attribute("latency_ms", total_ms)
            root_span.set_attribute("schema_valid", prediction is not None)
            root_span.set_attribute("cost_usd", cost_usd)

            telemetry = Telemetry(
                pipeline_name=self.name,
                model_id=self.model_id,
                parser_backend=parser_backend,
                latency_ms=total_ms,
                parse_latency_ms=parse_ms,
                llm_latency_ms=llm_ms,
                validate_latency_ms=val_ms,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                retry_count=retry_count,
                first_pass_valid=first_pass_valid,
                valid_after_retry=valid_after_retry,
                estimated_cost_usd=cost_usd,
                run_mode=mode,
                trace_id=trace_id,
                error=error_msg,
            )
            return ExtractionResult(
                doc_id=doc_id,
                prediction=prediction,
                raw_response=raw_response,
                extracted_context_chars=context_size,
                telemetry=telemetry,
            )

    async def extract(self, pdf_path: Path, doc_id: str, mode: str = "live") -> ExtractionResult:
        """Async entrypoint delegating to thread-safe extract_sync."""
        return self.extract_sync(pdf_path=pdf_path, doc_id=doc_id, mode=mode)
