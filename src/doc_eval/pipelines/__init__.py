"""Registry of interchangeable document extraction pipelines."""

from __future__ import annotations

from typing import Dict, List, Optional, Type

from doc_eval.pipelines.base import BasePipeline
from doc_eval.pipelines.docling_flash import DoclingFlashPipeline
from doc_eval.pipelines.native_vlm import NativeVLMPipeline
from doc_eval.pipelines.open_vlm import OpenVLMPipeline
from doc_eval.pipelines.pymupdf_mini import PyMuPDFMiniPipeline

PIPELINE_REGISTRY: Dict[str, Type[BasePipeline]] = {
    PyMuPDFMiniPipeline.name: PyMuPDFMiniPipeline,
    DoclingFlashPipeline.name: DoclingFlashPipeline,
    NativeVLMPipeline.name: NativeVLMPipeline,
    OpenVLMPipeline.name: OpenVLMPipeline,
}


def resolve_pipelines(spec: str, model_id: Optional[str] = None) -> List[BasePipeline]:
    """Resolve 'all' or comma-separated pipeline names into instantiated adapters."""
    normalized = spec.strip().lower()
    if normalized == "all":
        return [cls(model_id=model_id) if model_id else cls() for cls in PIPELINE_REGISTRY.values()]

    selected: List[BasePipeline] = []
    for raw_name in [part.strip() for part in normalized.split(",") if part.strip()]:
        if raw_name not in PIPELINE_REGISTRY:
            valid = ", ".join(PIPELINE_REGISTRY.keys())
            raise ValueError(f"Unknown pipeline '{raw_name}'. Valid options: {valid}, all")
        selected.append(PIPELINE_REGISTRY[raw_name](model_id=model_id) if model_id else PIPELINE_REGISTRY[raw_name]())
    if not selected:
        raise ValueError("No pipelines selected.")
    return selected
