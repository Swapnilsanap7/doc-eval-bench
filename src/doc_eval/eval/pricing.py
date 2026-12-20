"""Versioned token and image pricing tables for unit-economics telemetry."""

from __future__ import annotations

from typing import Dict

PRICING_TABLE_VERSION = "2026-12"

# USD per 1,000,000 tokens
MODEL_PRICING_PER_1M_USD: Dict[str, Dict[str, float]] = {
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "Qwen/Qwen2.5-VL-72B-Instruct": {"input": 0.40, "output": 0.40},
    "meta-llama/llama-4-scout-17b-16e-instruct": {"input": 0.11, "output": 0.34},
}


def estimate_image_tokens(width: int, height: int, pages: int = 1) -> int:
    """Estimate vision input tokens for rendered PDF pages."""
    tiles_w = max(1, (width + 511) // 512)
    tiles_h = max(1, (height + 511) // 512)
    per_page = 170 + 170 * (tiles_w * tiles_h)
    return per_page * max(1, pages)


def estimate_cost_usd(model_id: str, input_tokens: int, output_tokens: int) -> float:
    """Compute USD cost for a single extraction call from token counts."""
    if model_id.endswith(":free"):
        return 0.0
    rates = MODEL_PRICING_PER_1M_USD.get(model_id, {"input": 0.50, "output": 1.50})
    in_cost = (max(0, input_tokens) / 1_000_000.0) * rates["input"]
    out_cost = (max(0, output_tokens) / 1_000_000.0) * rates["output"]
    return round(in_cost + out_cost, 8)


def cost_per_1k_docs(total_cost_usd: float, num_docs: int) -> float:
    """Scale observed batch cost to USD per 1,000 processed documents."""
    if num_docs <= 0:
        return 0.0
    return round((total_cost_usd / num_docs) * 1000.0, 4)
