"""FastMCP Tool Server exposing doc-eval-bench to IDE agents (Claude, Cursor, Antigravity)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from fastmcp import FastMCP

from doc_eval.eval.metrics import score_extraction
from doc_eval.eval.runner import resolve_execution_mode
from doc_eval.pipelines import resolve_pipelines
from doc_eval.schemas import InvoiceExtraction
from doc_eval.storage import read_jsonl

ROOT_DIR = Path(__file__).resolve().parents[2]
GT_DIR = ROOT_DIR / "data" / "ground_truth"

mcp = FastMCP("doc-eval-bench")


@mcp.tool()
def run_single_eval(
    pdf_path: str,
    pipeline: str = "docling_flash",
    mode: str = "auto",
) -> Dict[str, Any]:
    """Run a single document extraction pipeline and score against ground truth if available."""
    target = Path(pdf_path)
    if not target.is_absolute():
        target = (ROOT_DIR / target).resolve()
    if not target.exists():
        raise FileNotFoundError(f"PDF file not found: {target}")

    pipes = resolve_pipelines(pipeline)
    if len(pipes) != 1:
        raise ValueError("Provide exactly one pipeline name for run_single_eval.")
    pipe = pipes[0]
    resolved_mode = resolve_execution_mode([pipe], mode)

    doc_id = target.stem
    extraction = pipe.extract_sync(target, doc_id=doc_id, mode=resolved_mode)
    gt_path = GT_DIR / f"{doc_id}.json"

    response: Dict[str, Any] = {
        "doc_id": doc_id,
        "pipeline_name": pipe.name,
        "model_id": pipe.model_id,
        "run_mode": resolved_mode,
        "prediction": extraction.prediction.model_dump(mode="json") if extraction.prediction else None,
        "math_diagnostics": extraction.prediction.math_diagnostics() if extraction.prediction else None,
        "telemetry": extraction.telemetry.to_dict(),
    }

    if gt_path.exists():
        gt = InvoiceExtraction.model_validate_json(gt_path.read_text(encoding="utf-8"))
        score = score_extraction(gt, extraction)
        response["ground_truth_matched"] = True
        response["score"] = score.to_dict()
    else:
        response["ground_truth_matched"] = False
        response["score"] = None

    return response


@mcp.tool()
def compare_pipelines(
    doc_id: str,
    results_path: str = "results/latest.jsonl",
) -> Dict[str, Any]:
    """Compare all benchmarked pipelines side-by-side on a single document ID."""
    path = Path(results_path)
    if not path.is_absolute():
        path = ROOT_DIR / path
    records = [r for r in read_jsonl(path) if r["doc_id"] == doc_id]
    if not records:
        return {"doc_id": doc_id, "found": False, "pipelines": []}

    dedup: Dict[str, Dict[str, Any]] = {}
    for rec in records:
        dedup[rec["pipeline_name"]] = rec

    comparisons: List[Dict[str, Any]] = []
    for p_name, rec in sorted(dedup.items()):
        sc = rec["score"]
        tel = rec["telemetry"]
        missed_header = [
            k for k, v in rec["field_diffs"]["header"].items() if not v.get("match", True)
        ]
        missed_items = [
            li for li in rec["field_diffs"]["line_items"] if li["status"] != "matched"
        ]
        comparisons.append(
            {
                "pipeline_name": p_name,
                "model_id": rec["model_id"],
                "line_item_f1": sc["line_item_f1"],
                "critical_exact_match_rate": sc["critical_exact_match_rate"],
                "schema_valid_final": sc["schema_valid_final"],
                "math_invariant_passed": sc["math_invariant_passed"],
                "latency_ms": tel["latency_ms"],
                "estimated_cost_usd": tel["estimated_cost_usd"],
                "missed_header_fields": missed_header,
                "line_item_issues_count": len(missed_items),
            }
        )

    comparisons.sort(key=lambda c: c["line_item_f1"], reverse=True)
    return {
        "doc_id": doc_id,
        "tier": records[0]["tier"],
        "tier_name": records[0]["tier_name"],
        "run_mode": records[0]["run_mode"],
        "found": True,
        "pipelines": comparisons,
    }


@mcp.tool()
def get_worst_failures(
    limit: int = 5,
    pipeline: Optional[str] = None,
    tier: Optional[int] = None,
    results_path: str = "results/latest.jsonl",
) -> List[Dict[str, Any]]:
    """Return the lowest-F1 document evaluations with diffs and math invariant diagnostics."""
    path = Path(results_path)
    if not path.is_absolute():
        path = ROOT_DIR / path
    records = read_jsonl(path)
    if pipeline:
        records = [r for r in records if r["pipeline_name"] == pipeline]
    if tier is not None:
        records = [r for r in records if int(r["tier"]) == int(tier)]

    dedup: Dict[tuple[str, str], Dict[str, Any]] = {}
    for rec in records:
        dedup[(rec["doc_id"], rec["pipeline_name"])] = rec

    ordered = sorted(
        dedup.values(),
        key=lambda r: (
            r["score"]["line_item_f1"],
            1 if r["score"]["math_invariant_passed"] else 0,
            r["score"]["critical_exact_match_rate"],
        ),
    )

    failures: List[Dict[str, Any]] = []
    for rec in ordered[: max(1, limit)]:
        sc = rec["score"]
        failures.append(
            {
                "doc_id": rec["doc_id"],
                "tier": rec["tier"],
                "tier_name": rec["tier_name"],
                "pipeline_name": rec["pipeline_name"],
                "line_item_f1": sc["line_item_f1"],
                "critical_exact_match_rate": sc["critical_exact_match_rate"],
                "schema_valid_final": sc["schema_valid_final"],
                "math_invariant_passed": sc["math_invariant_passed"],
                "latency_ms": rec["telemetry"]["latency_ms"],
                "extracted_context_chars": rec.get("extracted_context_chars", 0),
                "math_diagnostics": rec["field_diffs"]["math_diagnostics"],
                "header_mismatches": {
                    k: v
                    for k, v in rec["field_diffs"]["header"].items()
                    if not v.get("match", True)
                },
                "line_item_issues": [
                    li for li in rec["field_diffs"]["line_items"] if li["status"] != "matched"
                ],
            }
        )
    return failures


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
