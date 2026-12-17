"""OpenTelemetry instrumentation with JSONL span export for parse/LLM/validation waterfalls."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Sequence

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult

DEFAULT_TRACES_PATH = Path("results/traces.jsonl")


class JsonlSpanExporter(SpanExporter):
    """Thread-safe exporter persisting OpenTelemetry spans as structured JSONL."""

    def __init__(self, output_path: Path = DEFAULT_TRACES_PATH) -> None:
        self.output_path = output_path
        self._lock = threading.Lock()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        target_path = Path(os.environ.get("DOC_EVAL_TRACES_PATH", str(self.output_path)))
        lines: list[str] = []
        for span in spans:
            ctx = span.get_span_context()
            parent = span.parent
            start_ns = span.start_time or 0
            end_ns = span.end_time or start_ns
            duration_ms = round((end_ns - start_ns) / 1_000_000.0, 3)
            record = {
                "trace_id": format(ctx.trace_id, "032x") if ctx else "",
                "span_id": format(ctx.span_id, "016x") if ctx else "",
                "parent_span_id": format(parent.span_id, "016x") if parent else None,
                "name": span.name,
                "duration_ms": duration_ms,
                "status": span.status.status_code.name,
                "attributes": dict(span.attributes or {}),
            }
            lines.append(json.dumps(record))

        with self._lock:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            with target_path.open("a", encoding="utf-8") as fh:
                for line in lines:
                    fh.write(line + "\n")
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


_INITIALIZED = False
_INIT_LOCK = threading.Lock()


def configure_telemetry(trace_path: Path | None = None) -> TracerProvider:
    """Initialize global TracerProvider once with thread-safe JSONL export."""
    global _INITIALIZED
    target_path = trace_path or Path(os.environ.get("DOC_EVAL_TRACES_PATH", str(DEFAULT_TRACES_PATH)))
    with _INIT_LOCK:
        if not _INITIALIZED:
            provider = TracerProvider(resource=Resource.create({"service.name": "doc-eval-bench"}))
            provider.add_span_processor(SimpleSpanProcessor(JsonlSpanExporter(target_path)))
            trace.set_tracer_provider(provider)
            _INITIALIZED = True
    return trace.get_tracer_provider()  # type: ignore[return-value]


def get_tracer(name: str = "doc_eval") -> trace.Tracer:
    """Return configured OpenTelemetry tracer."""
    configure_telemetry()
    return trace.get_tracer(name)
