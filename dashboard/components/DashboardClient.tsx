"use client";

import React, { useMemo, useState } from "react";
import { FileText, Filter, Layers, Terminal } from "lucide-react";
import type { BenchmarkResults } from "@/types/results";
import { ParetoChart } from "@/components/ParetoChart";
import { LeaderboardTable } from "@/components/LeaderboardTable";
import { JsonDiffViewer } from "@/components/JsonDiffViewer";

interface DashboardClientProps {
  data: BenchmarkResults;
}

export function DashboardClient({ data }: DashboardClientProps) {
  const [activeTier, setActiveTier] = useState<number | "all">("all");
  const [selectedPipeline, setSelectedPipeline] = useState<string | null>(null);

  const togglePipeline = (name: string) => {
    setSelectedPipeline((prev) => (prev === name ? null : name));
  };

  const summaryStats = useMemo(() => {
    const rows = data.leaderboard.map((row) => {
      const m =
        activeTier === "all"
          ? row
          : data.tier_matrix[row.pipeline_name]?.[`tier_${activeTier}`] ?? row;
      return { name: row.pipeline_name, model: row.model_id, ...m };
    });

    const bestF1 = [...rows].sort(
      (a, b) => b.line_item_f1 - a.line_item_f1
    )[0];
    const cheapest = [...rows].sort(
      (a, b) => a.cost_per_1k_docs_usd - b.cost_per_1k_docs_usd
    )[0];
    const bestMath = [...rows].sort(
      (a, b) => b.math_invariant_pass_rate - a.math_invariant_pass_rate
    )[0];
    const fastest = [...rows]
      .filter((r) => r.p95_latency_ms > 0)
      .sort((a, b) => a.p95_latency_ms - b.p95_latency_ms)[0] ?? rows[0];

    return { bestF1, cheapest, bestMath, fastest };
  }, [data, activeTier]);

  const isOfflineSim = data.run_mode !== "live";

  return (
    <div className="min-h-screen bg-[#0d0e10] text-[#f3f4f6]">
      <div className="mx-auto max-w-[1440px] px-4 sm:px-6 py-6 space-y-6">
        {/* Header */}
        <header className="flex flex-col gap-4 border-b border-white/[0.08] pb-5 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-3">
              <div className="flex items-center gap-2">
                <Terminal
                  className="h-4 w-4 text-[#10b981]"
                  strokeWidth={1.5}
                />
                <h1 className="text-lg font-medium tracking-tight text-[#f3f4f6]">
                  doc-eval-bench
                </h1>
              </div>
              <span
                className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 font-mono text-xs ${
                  isOfflineSim
                    ? "border-[#f59e0b]/30 bg-[#f59e0b]/[0.08] text-[#f59e0b]"
                    : "border-[#10b981]/30 bg-[#10b981]/[0.08] text-[#10b981]"
                }`}
              >
                {isOfflineSim ? "Offline simulation" : "Live API telemetry"}
              </span>
            </div>
            <p className="mt-1 text-sm text-[#9ca3af]">
              Multi-pipeline document extraction benchmark and automated eval
              harness across {data.dataset.total_docs} stratified PDFs
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs font-mono tabular-nums text-[#9ca3af]">
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-white/[0.08] bg-[#141619] px-3 py-1.5">
              <FileText className="h-3.5 w-3.5 text-[#6b7280]" strokeWidth={1.5} />
              {data.dataset.total_docs} docs · {data.dataset.passes} passes ·{" "}
              {data.dataset.total_evaluations} runs
            </span>
            <span className="rounded-lg border border-white/[0.08] bg-[#141619] px-3 py-1.5 text-[#6b7280]">
              Pricing {data.pricing_version}
            </span>
          </div>
        </header>

        {/* Tier Filter Bar */}
        <section className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 inline-flex items-center gap-1.5 text-xs text-[#9ca3af]">
              <Layers className="h-3.5 w-3.5 text-[#6b7280]" strokeWidth={1.5} />
              Difficulty tier
            </span>
            <button
              type="button"
              onClick={() => setActiveTier("all")}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                activeTier === "all"
                  ? "border-[#10b981]/40 bg-[#10b981]/[0.1] text-[#f3f4f6]"
                  : "border-white/[0.08] bg-[#141619] text-[#9ca3af] hover:text-[#f3f4f6]"
              }`}
            >
              All tiers ({data.dataset.total_docs})
            </button>
            {data.dataset.tiers.map((t) => (
              <button
                key={t.tier}
                type="button"
                onClick={() => setActiveTier(t.tier)}
                className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                  activeTier === t.tier
                    ? "border-[#10b981]/40 bg-[#10b981]/[0.1] text-[#f3f4f6]"
                    : "border-white/[0.08] bg-[#141619] text-[#9ca3af] hover:text-[#f3f4f6]"
                }`}
              >
                Tier {t.tier}: {t.name}
              </button>
            ))}
          </div>

          {selectedPipeline && (
            <button
              type="button"
              onClick={() => setSelectedPipeline(null)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/[0.12] bg-[#1b1e23] px-3 py-1.5 font-mono text-xs text-[#f3f4f6] hover:border-white/[0.2]"
            >
              <Filter className="h-3.5 w-3.5 text-[#10b981]" strokeWidth={1.5} />
              Pipeline: {selectedPipeline} (clear)
            </button>
          )}
        </section>

        {/* Summary Stat Row */}
        <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="rounded-xl border border-white/[0.08] bg-[#141619] p-5">
            <div className="text-xs text-[#9ca3af]">Best Line-Item F1</div>
            <div className="mt-2 font-mono text-2xl font-medium tabular-nums text-[#f3f4f6]">
              {(summaryStats.bestF1.line_item_f1 * 100).toFixed(1)}%
            </div>
            <div className="mt-1 font-mono text-xs text-[#10b981]">
              {summaryStats.bestF1.name}
            </div>
          </div>

          <div className="rounded-xl border border-white/[0.08] bg-[#141619] p-5">
            <div className="text-xs text-[#9ca3af]">Lowest Cost / 1k Docs</div>
            <div className="mt-2 font-mono text-2xl font-medium tabular-nums text-[#f3f4f6]">
              ${summaryStats.cheapest.cost_per_1k_docs_usd.toFixed(2)}
            </div>
            <div className="mt-1 font-mono text-xs text-[#9ca3af]">
              {summaryStats.cheapest.name}
            </div>
          </div>

          <div className="rounded-xl border border-white/[0.08] bg-[#141619] p-5">
            <div className="text-xs text-[#9ca3af]">Best Math Invariant Pass</div>
            <div className="mt-2 font-mono text-2xl font-medium tabular-nums text-[#f3f4f6]">
              {(summaryStats.bestMath.math_invariant_pass_rate * 100).toFixed(1)}%
            </div>
            <div className="mt-1 font-mono text-xs text-[#9ca3af]">
              {summaryStats.bestMath.name}
            </div>
          </div>

          <div className="rounded-xl border border-white/[0.08] bg-[#141619] p-5">
            <div className="text-xs text-[#9ca3af]">Fastest p95 Latency</div>
            <div className="mt-2 font-mono text-2xl font-medium tabular-nums text-[#f3f4f6]">
              {(summaryStats.fastest.p95_latency_ms / 1000).toFixed(2)}s
            </div>
            <div className="mt-1 font-mono text-xs text-[#9ca3af]">
              {summaryStats.fastest.name}
            </div>
          </div>
        </section>

        {/* Leaderboard + Pareto Chart */}
        <section className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
          <div className="xl:col-span-7">
            <LeaderboardTable
              rows={data.leaderboard}
              tierMatrix={data.tier_matrix}
              activeTier={activeTier}
              selectedPipeline={selectedPipeline}
              onSelectPipeline={togglePipeline}
            />
          </div>
          <div className="xl:col-span-5">
            <ParetoChart
              points={data.pareto_points}
              selectedPipeline={selectedPipeline}
              onSelectPipeline={togglePipeline}
            />
          </div>
        </section>

        {/* Side-by-Side JSON Diff Viewer */}
        <section>
          <JsonDiffViewer
            evaluations={data.evaluations}
            activeTier={activeTier}
            selectedPipeline={selectedPipeline}
          />
        </section>

        {/* Empirical Post-Mortem */}
        <section className="rounded-xl border border-white/[0.08] bg-[#141619] p-5 space-y-4">
          <div>
            <h2 className="text-sm font-medium text-[#f3f4f6]">
              What failed and why — empirical post-mortem
            </h2>
            <p className="text-xs text-[#9ca3af]">
              Concrete failure modes surfaced by deterministic math invariants
              and stratified tier evaluation
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {data.post_mortem.map((item) => (
              <div
                key={item.id}
                className="rounded-lg border border-white/[0.08] bg-[#0d0e10] p-4 space-y-2"
              >
                <h3 className="text-xs font-medium text-[#f3f4f6]">
                  {item.title}
                </h3>
                <p className="text-xs text-[#d1d5db] leading-relaxed">
                  <span className="text-[#6b7280]">Pattern: </span>
                  {item.pattern}
                </p>
                <p className="text-xs text-[#9ca3af] leading-relaxed">
                  <span className="text-[#6b7280]">Root cause: </span>
                  {item.root_cause}
                </p>
                <p className="text-xs text-[#10b981] leading-relaxed">
                  <span className="text-[#6b7280]">Fix: </span>
                  {item.fix}
                </p>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
