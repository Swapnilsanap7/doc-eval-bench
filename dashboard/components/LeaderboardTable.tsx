"use client";

import React from "react";
import type { LeaderboardRow, TierSummary } from "@/types/results";

interface LeaderboardTableProps {
  rows: LeaderboardRow[];
  tierMatrix: Record<string, Record<string, TierSummary>>;
  activeTier: number | "all";
  selectedPipeline: string | null;
  onSelectPipeline: (name: string) => void;
}

export function LeaderboardTable({
  rows,
  tierMatrix,
  activeTier,
  selectedPipeline,
  onSelectPipeline,
}: LeaderboardTableProps) {
  const displayRows = rows.map((row) => {
    if (activeTier === "all") {
      return {
        ...row,
        metrics: row,
      };
    }
    const tierData = tierMatrix[row.pipeline_name]?.[`tier_${activeTier}`];
    return {
      ...row,
      metrics: tierData ?? row,
    };
  });

  displayRows.sort((a, b) => b.metrics.line_item_f1 - a.metrics.line_item_f1);

  return (
    <div className="rounded-xl border border-white/[0.08] bg-[#141619] overflow-hidden">
      <div className="flex items-center justify-between px-5 py-4 border-b border-white/[0.08]">
        <div>
          <h2 className="text-sm font-medium text-[#f3f4f6]">
            Pipeline leaderboard
          </h2>
          <p className="text-xs text-[#9ca3af]">
            {activeTier === "all"
              ? "Aggregated across all documents in this run"
              : `Filtered to Tier ${activeTier} documents`}
          </p>
        </div>
        <span className="font-mono text-xs text-[#6b7280]">
          Click a row to filter diffs
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-white/[0.08] text-xs font-medium text-[#9ca3af]">
              <th className="py-3 px-5">Pipeline</th>
              <th className="py-3 px-3 text-right">Line-Item F1</th>
              <th className="py-3 px-3 text-right">Critical Exact</th>
              <th className="py-3 px-3 text-right">Schema Valid</th>
              <th className="py-3 px-3 text-right">Math Pass</th>
              <th className="py-3 px-3 text-right">p95 Latency</th>
              <th className="py-3 px-3">Parse / LLM Split</th>
              <th className="py-3 px-5 text-right">Cost / 1k</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/[0.06] text-sm">
            {displayRows.map((item) => {
              const m = item.metrics;
              const isSelected = selectedPipeline === item.pipeline_name;
              const totalPhaseMs = Math.max(
                1,
                m.mean_parse_latency_ms + m.mean_llm_latency_ms
              );
              const parsePct = Math.round(
                (m.mean_parse_latency_ms / totalPhaseMs) * 100
              );

              return (
                <tr
                  key={item.pipeline_name}
                  onClick={() => onSelectPipeline(item.pipeline_name)}
                  className={`cursor-pointer transition-colors ${
                    isSelected
                      ? "bg-[#1b1e23]"
                      : "hover:bg-white/[0.02]"
                  }`}
                >
                  <td className="py-3.5 px-5">
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-2 w-2 rounded-full ${
                          m.line_item_f1 >= 0.92
                            ? "bg-[#10b981]"
                            : m.line_item_f1 >= 0.80
                              ? "bg-[#9ca3af]"
                              : "bg-[#ef4444]"
                        }`}
                      />
                      <span className="font-medium text-[#f3f4f6] font-mono text-xs">
                        {item.pipeline_name}
                      </span>
                    </div>
                    <div className="mt-0.5 pl-4 text-xs text-[#6b7280]">
                      {item.model_id} · {item.parser_backend}
                    </div>
                  </td>
                  <td className="py-3.5 px-3 text-right font-mono tabular-nums font-medium text-[#f3f4f6]">
                    {(m.line_item_f1 * 100).toFixed(1)}%
                  </td>
                  <td className="py-3.5 px-3 text-right font-mono tabular-nums text-[#9ca3af]">
                    {(m.critical_exact_match * 100).toFixed(1)}%
                  </td>
                  <td className="py-3.5 px-3 text-right font-mono tabular-nums text-[#9ca3af]">
                    {(m.schema_valid_final * 100).toFixed(1)}%
                  </td>
                  <td className="py-3.5 px-3 text-right font-mono tabular-nums">
                    <span
                      className={
                        m.math_invariant_pass_rate >= 0.95
                          ? "text-[#10b981]"
                          : m.math_invariant_pass_rate >= 0.85
                            ? "text-[#f3f4f6]"
                            : "text-[#ef4444]"
                      }
                    >
                      {(m.math_invariant_pass_rate * 100).toFixed(1)}%
                    </span>
                  </td>
                  <td className="py-3.5 px-3 text-right font-mono tabular-nums text-[#f3f4f6]">
                    {m.p95_latency_ms > 0 ? `${(m.p95_latency_ms / 1000).toFixed(2)}s` : 'n/a'}
                  </td>
                  <td className="py-3.5 px-3 min-w-[140px]">
                    <div className="flex h-1.5 w-full overflow-hidden rounded-full bg-white/[0.08]">
                      <div
                        className="bg-[#10b981]"
                        style={{ width: `${parsePct}%` }}
                        title={`Local parse: ${m.mean_parse_latency_ms.toFixed(0)}ms`}
                      />
                      <div
                        className="bg-[#6b7280]"
                        style={{ width: `${100 - parsePct}%` }}
                        title={`LLM call: ${m.mean_llm_latency_ms.toFixed(0)}ms`}
                      />
                    </div>
                    <div className="mt-1 flex justify-between font-mono text-[10px] text-[#6b7280] tabular-nums">
                      <span>{m.p95_latency_ms > 0 ? `${m.mean_parse_latency_ms.toFixed(0)}ms parse` : 'latency not captured'}</span>
                      <span>{m.p95_latency_ms > 0 ? `${m.mean_llm_latency_ms.toFixed(0)}ms model` : ''}</span>
                    </div>
                  </td>
                  <td className="py-3.5 px-5 text-right font-mono tabular-nums text-[#f3f4f6]">
                    ${m.cost_per_1k_docs_usd.toFixed(2)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
