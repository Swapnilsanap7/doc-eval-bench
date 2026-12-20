"""Typer CLI (`bench`) for running benchmarks, generating reports, inspecting diffs, and CI gating."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import pymupdf
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from doc_eval.eval.runner import aggregate_records, load_manifest, run_benchmark_sync
from doc_eval.schemas import InvoiceExtraction
from doc_eval.storage import export_web_json, read_jsonl, save_sqlite, write_jsonl

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

app = typer.Typer(help="doc-eval-bench: Unified Document Extraction Benchmark & Eval Harness")
console = Console()


def _render_leaderboard_table(leaderboard: list[dict], run_mode: str) -> Table:
    table = Table(title=f"Benchmark Leaderboard (mode={run_mode})")
    table.add_column("Pipeline", style="bold cyan")
    table.add_column("Model")
    table.add_column("Line-Item F1", justify="right")
    table.add_column("Critical Exact", justify="right")
    table.add_column("Schema Valid", justify="right")
    table.add_column("Math Pass", justify="right")
    table.add_column("p50 Latency", justify="right")
    table.add_column("p95 Latency", justify="right")
    table.add_column("Cost / 1k Docs", justify="right")

    for row in leaderboard:
        table.add_row(
            row["pipeline_name"],
            row["model_id"],
            f"{row['line_item_f1'] * 100:.1f}%",
            f"{row['critical_exact_match'] * 100:.1f}%",
            f"{row['schema_valid_final'] * 100:.1f}%",
            f"{row['math_invariant_pass_rate'] * 100:.1f}%",
            f"{row['p50_latency_ms'] / 1000:.2f}s",
            f"{row['p95_latency_ms'] / 1000:.2f}s",
            f"${row['cost_per_1k_docs_usd']:.2f}",
        )
    return table


def _render_markdown_summary(leaderboard: list[dict], run_mode: str) -> str:
    lines = [
        f"<!-- Generated programmatically by `bench report` (run_mode={run_mode}) -->",
        "| Pipeline | Model | Line-Item F1 | Schema Valid | Math Pass | p95 Latency | Cost / 1k Docs |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in leaderboard:
        lines.append(
            f"| `{row['pipeline_name']}` | `{row['model_id']}` | "
            f"{row['line_item_f1'] * 100:.1f}% | {row['schema_valid_final'] * 100:.1f}% | "
            f"{row['math_invariant_pass_rate'] * 100:.1f}% | {row['p95_latency_ms'] / 1000:.2f}s | "
            f"${row['cost_per_1k_docs_usd']:.2f} |"
        )
    return "\n".join(lines)


@app.command("validate-dataset")
def validate_dataset() -> None:
    """Validate all 40 golden PDFs and ground-truth JSON schemas + math invariants."""
    docs = load_manifest(subset="all")
    tier_counts = {1: 0, 2: 0, 3: 0, 4: 0}
    canary_count = 0
    errors: list[str] = []

    for doc_meta in docs:
        tier = int(doc_meta["tier"])
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        if doc_meta.get("is_canary"):
            canary_count += 1

        pdf_path = Path(doc_meta["pdf_path"])
        gt_path = Path(doc_meta["gt_path"])
        if not pdf_path.exists():
            errors.append(f"Missing PDF: {pdf_path}")
            continue
        if not gt_path.exists():
            errors.append(f"Missing GT JSON: {gt_path}")
            continue

        gt = InvoiceExtraction.model_validate_json(gt_path.read_text(encoding="utf-8"))
        if not gt.math_invariant_passed:
            errors.append(f"Math invariant failed on GT: {doc_meta['doc_id']}")

        if tier == 3:
            pdf = pymupdf.open(str(pdf_path))
            txt = "".join(page.get_text("text") for page in pdf).strip()
            pdf.close()
            if len(txt) > 0:
                errors.append(f"Tier 3 PDF {doc_meta['doc_id']} unexpectedly contains vector text ({len(txt)} chars)")

    if errors:
        for err in errors:
            console.print(f"[red]ERROR:[/red] {err}")
        raise typer.Exit(code=1)

    console.print(
        f"[green]Dataset valid:[/green] {len(docs)} documents "
        f"(tiers={tier_counts}, canary={canary_count}), 100% schema & math invariants passed."
    )


@app.command("run")
def run_cmd(
    pipelines: str = typer.Option("all", "--pipelines", help="Comma-separated pipeline names or 'all'"),
    subset: str = typer.Option("all", "--subset", help="Dataset subset: 'all' or 'canary'"),
    passes: int = typer.Option(3, "--passes", min=1, help="Number of evaluation passes"),
    mode: str = typer.Option("auto", "--mode", help="Execution mode: auto | live | offline-sim"),
    concurrency: int = typer.Option(4, "--concurrency", min=1, help="Max concurrent evaluations"),
    out: Path = typer.Option(Path("results/latest.jsonl"), "--out", help="Output JSONL path"),
    export_web: Optional[Path] = typer.Option(None, "--export-web", help="Optional path for dashboard results.json"),
    fail_under_f1: Optional[float] = typer.Option(None, "--fail-under-f1", help="CI gate: minimum Line-Item F1 (0..1)"),
    fail_under_schema: Optional[float] = typer.Option(None, "--fail-under-schema", help="CI gate: minimum Schema Valid rate (0..1)"),
    model: Optional[str] = typer.Option(None, "--model", help="Override model id for selected pipeline(s), e.g. liquid/lfm-3-1.7b:free"),
) -> None:
    """Run multi-pipeline benchmark, persist SQLite + JSONL, and enforce optional CI gates."""
    try:
        result = run_benchmark_sync(
            pipeline_spec=pipelines,
            subset=subset,
            passes=passes,
            mode=mode,
            concurrency=concurrency,
            show_progress=True,
            model_id=model,
        )
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Benchmark run failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    save_sqlite(result)
    write_jsonl(result["records"], out)
    if export_web is not None:
        export_web_json(result["records"], export_web)

    leaderboard = result["summaries"]["leaderboard"]
    console.print(_render_leaderboard_table(leaderboard, result["run_mode"]))
    console.print(f"Saved {len(result['records'])} records to [cyan]{out}[/cyan] and SQLite [cyan]results/bench.db[/cyan].")
    if export_web is not None:
        console.print(f"Exported web dashboard payload to [cyan]{export_web}[/cyan].")

    # CI Regression Gate enforcement
    gate_failed = False
    for row in leaderboard:
        if fail_under_f1 is not None and row["line_item_f1"] < fail_under_f1:
            console.print(
                f"[red]CI GATE FAILED:[/red] {row['pipeline_name']} Line-Item F1 "
                f"({row['line_item_f1']:.4f}) < threshold ({fail_under_f1:.4f})"
            )
            gate_failed = True
        if fail_under_schema is not None and row["schema_valid_final"] < fail_under_schema:
            console.print(
                f"[red]CI GATE FAILED:[/red] {row['pipeline_name']} Schema Valid "
                f"({row['schema_valid_final']:.4f}) < threshold ({fail_under_schema:.4f})"
            )
            gate_failed = True

    if gate_failed:
        raise typer.Exit(code=1)


@app.command("report")
def report_cmd(
    results_path: Path = typer.Argument(Path("results/latest.jsonl"), help="Path to JSONL benchmark output"),
    export_web: Optional[Path] = typer.Option(None, "--export-web", help="Export static Next.js results.json"),
    markdown_out: Optional[Path] = typer.Option(None, "--markdown-out", help="Write Markdown table snippet"),
) -> None:
    """Summarize benchmark JSONL results and optionally export web/Markdown outputs."""
    records = read_jsonl(results_path)
    if not records:
        console.print("[red]No records found in JSONL.[/red]")
        raise typer.Exit(code=1)

    run_mode = records[0].get("run_mode", "unknown")
    summaries = aggregate_records(records)
    leaderboard = summaries["leaderboard"]
    console.print(_render_leaderboard_table(leaderboard, run_mode))

    # Tier breakdown table
    tier_table = Table(title="Line-Item F1 by Difficulty Tier")
    tier_table.add_column("Pipeline", style="bold cyan")
    for t in (1, 2, 3, 4):
        tier_table.add_column(f"Tier {t}", justify="right")
    for row in leaderboard:
        p_name = row["pipeline_name"]
        t_map = summaries["tier_matrix"].get(p_name, {})
        tier_table.add_row(
            p_name,
            *[
                f"{t_map[f'tier_{t}']['line_item_f1'] * 100:.1f}%" if f"tier_{t}" in t_map else "-"
                for t in (1, 2, 3, 4)
            ],
        )
    console.print(tier_table)

    if export_web is not None:
        export_web_json(records, export_web)
        console.print(f"Exported dashboard JSON to [cyan]{export_web}[/cyan].")

    if markdown_out is not None:
        md = _render_markdown_summary(leaderboard, run_mode)
        markdown_out.parent.mkdir(parents=True, exist_ok=True)
        markdown_out.write_text(md, encoding="utf-8")
        console.print(f"Wrote Markdown table to [cyan]{markdown_out}[/cyan].")


@app.command("diff")
def diff_cmd(
    results_path: Path = typer.Argument(Path("results/latest.jsonl"), help="Path to JSONL benchmark output"),
    pipeline: Optional[str] = typer.Option(None, "--pipeline", help="Filter by pipeline name"),
    doc_id: Optional[str] = typer.Option(None, "--doc-id", help="Inspect a specific document ID"),
    worst: int = typer.Option(5, "--worst", min=1, help="Number of worst-scoring documents to show"),
) -> None:
    """Inspect ground-truth vs predicted diffs and math diagnostics for failing documents."""
    records = read_jsonl(results_path)
    if pipeline:
        records = [r for r in records if r["pipeline_name"] == pipeline]
    if doc_id:
        records = [r for r in records if r["doc_id"] == doc_id]

    if not records:
        console.print("[yellow]No matching records found.[/yellow]")
        raise typer.Exit(code=0)

    # Deduplicate to pass 1 / latest pass per (doc_id, pipeline)
    dedup: dict[tuple[str, str], dict] = {}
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
    selected = ordered if doc_id else ordered[:worst]

    for rec in selected:
        sc = rec["score"]
        tel = rec["telemetry"]
        header = (
            f"{rec['doc_id']} | {rec['pipeline_name']} ({rec['tier_name']}) | "
            f"F1={sc['line_item_f1'] * 100:.1f}% | Exact={sc['critical_exact_match_rate'] * 100:.1f}% | "
            f"Schema={sc['schema_valid_final']} | Math={sc['math_invariant_passed']} | "
            f"Latency={tel['latency_ms']:.0f}ms"
        )
        mismatches = [
            f"  - {k}: GT={v['ground_truth']!r} vs PRED={v['predicted']!r}"
            for k, v in rec["field_diffs"]["header"].items()
            if not v.get("match", True)
        ]
        line_issues = [
            f"  - [{li['status'].upper()}] score={li['match_score']} | GT={li['gt_item']} | PRED={li['pred_item']}"
            for li in rec["field_diffs"]["line_items"]
            if li["status"] != "matched"
        ]
        math_diag = json.dumps(rec["field_diffs"]["math_diagnostics"])
        body_lines = [
            "Header mismatches:" if mismatches else "Header mismatches: none",
            *mismatches,
            "Line-item diffs:" if line_issues else "Line-item diffs: all rows matched",
            *line_issues,
            f"Math diagnostics: {math_diag}",
        ]
        console.print(Panel("\n".join(body_lines), title=header, border_style="red" if not sc["math_invariant_passed"] or sc["line_item_f1"] < 0.8 else "yellow"))


if __name__ == "__main__":
    app()
