"""Integration tests for runner, SQLite/JSONL storage, CLI regression gates, OpenTelemetry, and FastMCP."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from doc_eval.cli import app
from doc_eval.eval.runner import run_benchmark_sync
from doc_eval.mcp_server import compare_pipelines, get_worst_failures, run_single_eval
from doc_eval.storage import export_web_json, save_sqlite, write_jsonl

runner = CliRunner()


def test_canary_benchmark_storage_otel_and_mcp(tmp_path: Path, monkeypatch):
    traces_file = tmp_path / "traces.jsonl"
    monkeypatch.setenv("DOC_EVAL_TRACES_PATH", str(traces_file))

    result = run_benchmark_sync(
        pipeline_spec="docling_flash,pymupdf_mini",
        subset="canary",
        passes=1,
        mode="offline-sim",
        concurrency=4,
        show_progress=False,
    )
    assert result["run_mode"] == "offline-sim"
    assert len(result["records"]) == 24  # 12 canary docs x 2 pipelines

    db_path = tmp_path / "bench.db"
    jsonl_path = tmp_path / "canary.jsonl"
    web_path = tmp_path / "results.json"

    save_sqlite(result, db_path=db_path)
    write_jsonl(result["records"], jsonl_path)
    payload = export_web_json(result["records"], web_path)

    assert db_path.exists()
    assert jsonl_path.exists()
    assert web_path.exists()
    assert payload["run_mode"] == "offline-sim"
    assert len(payload["leaderboard"]) == 2

    # Check OpenTelemetry spans exported
    assert traces_file.exists()
    spans = [json.loads(line) for line in traces_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    span_names = {s["name"] for s in spans}
    assert {"parse_pdf", "llm_call", "validate_schema"}.issubset(span_names)

    # Test MCP tools directly
    compare_fn = getattr(compare_pipelines, "fn", compare_pipelines)
    worst_fn = getattr(get_worst_failures, "fn", get_worst_failures)
    single_fn = getattr(run_single_eval, "fn", run_single_eval)

    cmp_res = compare_fn(doc_id="tier3_scan_01", results_path=str(jsonl_path))
    assert cmp_res["found"] is True
    assert len(cmp_res["pipelines"]) == 2

    worst = worst_fn(limit=3, pipeline="pymupdf_mini", results_path=str(jsonl_path))
    assert len(worst) == 3
    assert worst[0]["line_item_f1"] <= worst[-1]["line_item_f1"]

    single = single_fn(
        pdf_path="data/golden_pdfs/tier1_clean_01.pdf",
        pipeline="docling_flash",
        mode="offline-sim",
    )
    assert single["ground_truth_matched"] is True
    assert single["score"]["line_item_f1"] == 1.0


def test_cli_regression_gate_and_report(tmp_path: Path):
    out_jsonl = tmp_path / "gate.jsonl"
    res_fail = runner.invoke(
        app,
        [
            "run",
            "--pipelines",
            "pymupdf_mini",
            "--subset",
            "canary",
            "--passes",
            "1",
            "--mode",
            "offline-sim",
            "--out",
            str(out_jsonl),
            "--fail-under-f1",
            "0.99",
        ],
    )
    assert res_fail.exit_code == 1
    assert "CI GATE FAILED" in res_fail.stdout

    web_out = tmp_path / "web.json"
    md_out = tmp_path / "summary.md"
    res_report = runner.invoke(
        app,
        [
            "report",
            str(out_jsonl),
            "--export-web",
            str(web_out),
            "--markdown-out",
            str(md_out),
        ],
    )
    assert res_report.exit_code == 0
    assert web_out.exists()
    assert md_out.exists()

    res_diff = runner.invoke(
        app,
        ["diff", str(out_jsonl), "--pipeline", "pymupdf_mini", "--worst", "2"],
    )
    assert res_diff.exit_code == 0
