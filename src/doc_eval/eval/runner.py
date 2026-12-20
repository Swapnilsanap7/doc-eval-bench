"""Multi-pass benchmark runner with warmup, ThreadPoolExecutor concurrency, telemetry, and p95."""

from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

from doc_eval.eval.metrics import score_extraction
from doc_eval.eval.pricing import cost_per_1k_docs
from doc_eval.pipelines import resolve_pipelines
from doc_eval.pipelines.base import BasePipeline
from doc_eval.schemas import InvoiceExtraction

ROOT_DIR = Path(__file__).resolve().parents[3]
DEFAULT_MANIFEST = ROOT_DIR / "data" / "manifest.json"


def load_manifest(subset: str = "all", manifest_path: Path = DEFAULT_MANIFEST) -> List[Dict[str, Any]]:
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    docs: List[Dict[str, Any]] = payload["documents"]
    if subset == "canary":
        return [d for d in docs if d.get("is_canary")]
    if subset == "all":
        return docs
    raise ValueError(f"Unknown subset '{subset}'. Use 'all' or 'canary'.")


def resolve_execution_mode(pipelines: List[BasePipeline], requested_mode: str) -> str:
    mode = requested_mode.strip().lower()
    if mode in {"live", "offline-sim"}:
        if mode == "live":
            missing = [p.name for p in pipelines if not p.has_live_credentials()]
            if missing:
                raise RuntimeError(
                    f"Missing live API credentials for pipeline(s): {', '.join(missing)}. "
                    "Set keys in .env or ~/.env, or pass --mode offline-sim."
                )
        return mode
    if mode == "auto":
        missing = [p.name for p in pipelines if not p.has_live_credentials()]
        if not missing:
            return "live"
        raise RuntimeError(
            f"Cannot run in 'live' mode because credentials are missing for: {', '.join(missing)}. "
            "Add provider API keys to .env / ~/.env, or explicitly pass --mode offline-sim."
        )
    raise ValueError(f"Unsupported mode '{requested_mode}'. Choose auto, live, or offline-sim.")


def run_benchmark_sync(
    pipeline_spec: str = "all",
    subset: str = "all",
    passes: int = 3,
    mode: str = "auto",
    concurrency: int = 4,
    show_progress: bool = True,
    manifest_path: Path = DEFAULT_MANIFEST,
    model_id: str | None = None,
) -> Dict[str, Any]:
    """Execute multi-pass benchmark across selected pipelines using native ThreadPoolExecutor."""
    pipelines = resolve_pipelines(pipeline_spec, model_id=model_id)
    resolved_mode = resolve_execution_mode(pipelines, mode)
    docs = load_manifest(subset=subset, manifest_path=manifest_path)

    run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    created_at = datetime.now(timezone.utc).isoformat()

    # Unlogged warmup pass in live mode to eliminate cold-start p95 skew
    if resolved_mode == "live" and docs:
        warmup_pdf = ROOT_DIR / docs[0]["pdf_path"]
        for pipe in pipelines:
            try:
                pipe.extract_sync(warmup_pdf, docs[0]["doc_id"], mode="live")
            except Exception:
                pass

    jobs = [
        (pipe, doc_meta, pass_idx)
        for pass_idx in range(1, passes + 1)
        for pipe in pipelines
        for doc_meta in docs
    ]

    def _run_one(pipe: BasePipeline, doc_meta: Dict[str, Any], pass_idx: int) -> Dict[str, Any]:
        pdf_path = ROOT_DIR / doc_meta["pdf_path"]
        gt_path = ROOT_DIR / doc_meta["gt_path"]
        gt = InvoiceExtraction.model_validate_json(gt_path.read_text(encoding="utf-8"))
        extraction = pipe.extract_sync(pdf_path, doc_meta["doc_id"], mode=resolved_mode)
        doc_score = score_extraction(gt, extraction)
        pred_dict = extraction.prediction.model_dump(mode="json") if extraction.prediction else None
        gt_dict = gt.model_dump(mode="json")

        return {
            "run_id": run_id,
            "created_at": created_at,
            "run_mode": resolved_mode,
            "subset": subset,
            "pass_idx": pass_idx,
            "doc_id": doc_meta["doc_id"],
            "tier": doc_meta["tier"],
            "tier_name": doc_meta["tier_name"],
            "is_canary": bool(doc_meta.get("is_canary")),
            "pipeline_name": pipe.name,
            "paradigm": pipe.paradigm,
            "model_id": pipe.model_id,
            "extracted_context_chars": extraction.extracted_context_chars,
            "ground_truth": gt_dict,
            "prediction": pred_dict,
            "score": doc_score.to_dict(),
            "telemetry": extraction.telemetry.to_dict(),
            "field_diffs": doc_score.field_diffs,
        }

    records: List[Dict[str, Any]] = []
    max_workers = max(1, concurrency)

    if show_progress:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total}"),
            TimeElapsedColumn(),
        ) as progress:
            task_id = progress.add_task(f"Running {resolved_mode} benchmark...", total=len(jobs))
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = [pool.submit(_run_one, pipe, doc_meta, pass_idx) for pipe, doc_meta, pass_idx in jobs]
                for fut in as_completed(futures):
                    records.append(fut.result())
                    progress.advance(task_id, 1)
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(_run_one, pipe, doc_meta, pass_idx) for pipe, doc_meta, pass_idx in jobs]
            for fut in as_completed(futures):
                records.append(fut.result())

    records.sort(key=lambda r: (r["pass_idx"], r["pipeline_name"], r["tier"], r["doc_id"]))
    summaries = aggregate_records(records)
    return {
        "run_id": run_id,
        "created_at": created_at,
        "run_mode": resolved_mode,
        "subset": subset,
        "passes": passes,
        "num_docs": len(docs),
        "records": records,
        "summaries": summaries,
    }


async def run_benchmark(
    pipeline_spec: str = "all",
    subset: str = "all",
    passes: int = 3,
    mode: str = "auto",
    concurrency: int = 4,
    show_progress: bool = True,
    manifest_path: Path = DEFAULT_MANIFEST,
) -> Dict[str, Any]:
    """Async entrypoint delegating to thread-pool runner."""
    return run_benchmark_sync(
        pipeline_spec=pipeline_spec,
        subset=subset,
        passes=passes,
        mode=mode,
        concurrency=concurrency,
        show_progress=show_progress,
        manifest_path=manifest_path,
    )


def _aggregate_group(group: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(group)
    if n == 0:
        return {}
    latencies = [r["telemetry"]["latency_ms"] for r in group]
    parse_lats = [r["telemetry"]["parse_latency_ms"] for r in group]
    llm_lats = [r["telemetry"]["llm_latency_ms"] for r in group]
    f1s = [r["score"]["line_item_f1"] for r in group]
    crit = [r["score"]["critical_exact_match_rate"] for r in group]
    schema_1st = [1.0 if r["score"]["schema_valid_first_pass"] else 0.0 for r in group]
    schema_final = [1.0 if r["score"]["schema_valid_final"] else 0.0 for r in group]
    math_pass = [1.0 if r["score"]["math_invariant_passed"] else 0.0 for r in group]
    total_cost = sum(r["telemetry"]["estimated_cost_usd"] for r in group)

    return {
        "count": n,
        "line_item_f1": round(float(np.mean(f1s)), 4),
        "critical_exact_match": round(float(np.mean(crit)), 4),
        "schema_valid_first_pass": round(float(np.mean(schema_1st)), 4),
        "schema_valid_final": round(float(np.mean(schema_final)), 4),
        "math_invariant_pass_rate": round(float(np.mean(math_pass)), 4),
        "p50_latency_ms": round(float(np.percentile(latencies, 50)), 2),
        "p95_latency_ms": round(float(np.percentile(latencies, 95)), 2),
        "mean_parse_latency_ms": round(float(np.mean(parse_lats)), 2),
        "mean_llm_latency_ms": round(float(np.mean(llm_lats)), 2),
        "total_cost_usd": round(float(total_cost), 6),
        "cost_per_1k_docs_usd": cost_per_1k_docs(total_cost, n),
    }


def aggregate_records(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute overall pipeline leaderboard and tier-by-pipeline matrix."""
    by_pipeline: Dict[str, List[Dict[str, Any]]] = {}
    for rec in records:
        by_pipeline.setdefault(rec["pipeline_name"], []).append(rec)

    leaderboard: List[Dict[str, Any]] = []
    tier_matrix: Dict[str, Dict[str, Any]] = {}

    for p_name, p_recs in by_pipeline.items():
        agg = _aggregate_group(p_recs)
        agg["pipeline_name"] = p_name
        agg["model_id"] = p_recs[0]["model_id"]
        agg["paradigm"] = p_recs[0].get("paradigm", "")
        agg["parser_backend"] = p_recs[0]["telemetry"].get("parser_backend", "")
        leaderboard.append(agg)

        tiers: Dict[str, Any] = {}
        for tier in (1, 2, 3, 4):
            t_recs = [r for r in p_recs if r["tier"] == tier]
            if t_recs:
                tiers[f"tier_{tier}"] = _aggregate_group(t_recs)
        tier_matrix[p_name] = tiers

    leaderboard.sort(key=lambda row: row["line_item_f1"], reverse=True)
    return {
        "leaderboard": leaderboard,
        "tier_matrix": tier_matrix,
    }
