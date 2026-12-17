"use client";

import React, { useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Code2, XCircle } from "lucide-react";
import type { EvaluationRecord } from "@/types/results";

interface JsonDiffViewerProps {
  evaluations: EvaluationRecord[];
  activeTier: number | "all";
  selectedPipeline: string | null;
}

export function JsonDiffViewer({
  evaluations,
  activeTier,
  selectedPipeline,
}: JsonDiffViewerProps) {
  const [statusFilter, setStatusFilter] = useState<
    "all" | "math_fail" | "low_f1" | "schema_fail"
  >("all");
  const [showRawJson, setShowRawJson] = useState(false);

  const filtered = useMemo(() => {
    return evaluations
      .filter((ev) => {
        if (activeTier !== "all" && ev.tier !== activeTier) return false;
        if (selectedPipeline && ev.pipeline_name !== selectedPipeline)
          return false;
        if (statusFilter === "math_fail" && ev.score.math_invariant_passed)
          return false;
        if (statusFilter === "low_f1" && ev.score.line_item_f1 >= 0.95)
          return false;
        if (statusFilter === "schema_fail" && ev.score.schema_valid_final)
          return false;
        return true;
      })
      .sort((a, b) => {
        if (a.score.line_item_f1 !== b.score.line_item_f1) {
          return a.score.line_item_f1 - b.score.line_item_f1;
        }
        return (
          Number(a.score.math_invariant_passed) -
          Number(b.score.math_invariant_passed)
        );
      });
  }, [evaluations, activeTier, selectedPipeline, statusFilter]);

  const [selectedKey, setSelectedKey] = useState<string | null>(null);

  const activeEval = useMemo(() => {
    if (filtered.length === 0) return null;
    const found = filtered.find(
      (ev) => `${ev.doc_id}:${ev.pipeline_name}` === selectedKey
    );
    return found ?? filtered[0];
  }, [filtered, selectedKey]);

  return (
    <div className="rounded-xl border border-white/[0.08] bg-[#141619] overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 border-b border-white/[0.08]">
        <div>
          <h2 className="text-sm font-medium text-[#f3f4f6]">
            Document inspector & JSON diff viewer
          </h2>
          <p className="text-xs text-[#9ca3af]">
            Side-by-side ground truth vs. prediction sorted by lowest F1 first
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              ["all", "All runs"],
              ["low_f1", "F1 < 95%"],
              ["math_fail", "Math failed"],
              ["schema_fail", "Schema failed"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setStatusFilter(key)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors border ${
                statusFilter === key
                  ? "bg-[#1b1e23] text-[#f3f4f6] border-white/[0.16]"
                  : "bg-transparent text-[#9ca3af] border-white/[0.06] hover:text-[#f3f4f6]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12">
        {/* Left list */}
        <div className="lg:col-span-4 border-b lg:border-b-0 lg:border-r border-white/[0.08] max-h-[560px] overflow-y-auto divide-y divide-white/[0.06]">
          {filtered.length === 0 ? (
            <div className="p-6 text-xs text-[#6b7280]">
              No evaluations match the current tier, pipeline, and status filter.
            </div>
          ) : (
            filtered.map((ev) => {
              const key = `${ev.doc_id}:${ev.pipeline_name}`;
              const isSelected =
                activeEval &&
                `${activeEval.doc_id}:${activeEval.pipeline_name}` === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setSelectedKey(key)}
                  className={`w-full text-left px-4 py-3 transition-colors ${
                    isSelected ? "bg-[#1b1e23]" : "hover:bg-white/[0.02]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-medium text-[#f3f4f6]">
                      {ev.doc_id}
                    </span>
                    <span
                      className={`font-mono text-xs tabular-nums ${
                        ev.score.line_item_f1 >= 0.95
                          ? "text-[#10b981]"
                          : ev.score.line_item_f1 >= 0.75
                            ? "text-[#f3f4f6]"
                            : "text-[#ef4444]"
                      }`}
                    >
                      {(ev.score.line_item_f1 * 100).toFixed(1)}% F1
                    </span>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px] text-[#9ca3af]">
                    <span className="font-mono">{ev.pipeline_name}</span>
                    <span className="flex items-center gap-1.5 font-mono">
                      {!ev.score.schema_valid_final ? (
                        <span className="text-[#ef4444]">Schema fail</span>
                      ) : !ev.score.math_invariant_passed ? (
                        <span className="text-[#ef4444]">Math fail</span>
                      ) : (
                        <span className="text-[#6b7280]">
                          {ev.telemetry.latency_ms.toFixed(0)}ms
                        </span>
                      )}
                    </span>
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* Right detail viewer */}
        <div className="lg:col-span-8 p-5 space-y-5 max-h-[560px] overflow-y-auto">
          {activeEval ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-sm font-medium text-[#f3f4f6]">
                      {activeEval.doc_id}
                    </span>
                    <span className="text-xs text-[#6b7280]">·</span>
                    <span className="font-mono text-xs text-[#9ca3af]">
                      {activeEval.pipeline_name} ({activeEval.model_id})
                    </span>
                  </div>
                  <div className="mt-1 text-xs text-[#6b7280] font-mono tabular-nums">
                    Tier {activeEval.tier} ({activeEval.tier_name}) · Context:{" "}
                    {activeEval.extracted_context_chars} chars/bytes · Cost: $
                    {activeEval.telemetry.estimated_cost_usd.toFixed(5)}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setShowRawJson((v) => !v)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-white/[0.1] px-3 py-1.5 text-xs text-[#9ca3af] hover:text-[#f3f4f6] transition-colors"
                >
                  <Code2 className="h-3.5 w-3.5" strokeWidth={1.5} />
                  {showRawJson ? "Structured diff" : "Raw JSON"}
                </button>
              </div>

              {/* Signature Math Reconciliation Strip */}
              <div
                className={`rounded-lg border p-3.5 ${
                  activeEval.score.math_invariant_passed
                    ? "border-[#10b981]/30 bg-[#10b981]/[0.05]"
                    : "border-[#ef4444]/35 bg-[#ef4444]/[0.06]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-medium">
                    {activeEval.score.math_invariant_passed ? (
                      <>
                        <CheckCircle2
                          className="h-4 w-4 text-[#10b981]"
                          strokeWidth={1.5}
                        />
                        <span className="text-[#10b981]">
                          Deterministic math invariant passed
                        </span>
                      </>
                    ) : (
                      <>
                        <AlertTriangle
                          className="h-4 w-4 text-[#ef4444]"
                          strokeWidth={1.5}
                        />
                        <span className="text-[#ef4444]">
                          Math invariant reconciliation failed
                        </span>
                      </>
                    )}
                  </div>
                  {activeEval.field_diffs.math_diagnostics.grand_total_delta && (
                    <span className="font-mono text-xs tabular-nums text-[#9ca3af]">
                      Grand delta:{" "}
                      {activeEval.field_diffs.math_diagnostics.grand_total_delta}
                    </span>
                  )}
                </div>

                {activeEval.field_diffs.math_diagnostics.items_sum ? (
                  <div className="mt-2 font-mono text-xs tabular-nums text-[#d1d5db] flex flex-wrap gap-x-3 gap-y-1">
                    <span>
                      ∑ items = {activeEval.field_diffs.math_diagnostics.items_sum}
                    </span>
                    <span className="text-[#6b7280]">|</span>
                    <span>
                      subtotal {activeEval.field_diffs.math_diagnostics.subtotal} -
                      discount{" "}
                      {activeEval.field_diffs.math_diagnostics.discount_amount} +
                      tax {activeEval.field_diffs.math_diagnostics.tax_amount} =
                      expected{" "}
                      {activeEval.field_diffs.math_diagnostics.expected_grand_total}
                    </span>
                    <span className="text-[#6b7280]">vs</span>
                    <span>
                      extracted{" "}
                      {activeEval.field_diffs.math_diagnostics.grand_total}
                    </span>
                  </div>
                ) : (
                  <div className="mt-1.5 font-mono text-xs text-[#ef4444]">
                    {activeEval.field_diffs.math_diagnostics.error ??
                      "Schema validation failed before math reconciliation."}
                  </div>
                )}
              </div>

              {showRawJson ? (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="rounded-lg border border-white/[0.08] bg-[#0d0e10] p-3">
                    <div className="mb-2 text-xs font-medium text-[#9ca3af]">
                      Ground truth JSON
                    </div>
                    <pre className="font-mono text-[11px] leading-relaxed text-[#d1d5db] overflow-x-auto max-h-72">
                      {JSON.stringify(activeEval.ground_truth, null, 2)}
                    </pre>
                  </div>
                  <div className="rounded-lg border border-white/[0.08] bg-[#0d0e10] p-3">
                    <div className="mb-2 text-xs font-medium text-[#9ca3af]">
                      Predicted JSON
                    </div>
                    <pre className="font-mono text-[11px] leading-relaxed text-[#d1d5db] overflow-x-auto max-h-72">
                      {activeEval.prediction
                        ? JSON.stringify(activeEval.prediction, null, 2)
                        : JSON.stringify(
                            { error: activeEval.telemetry.error ?? "No valid JSON" },
                            null,
                            2
                          )}
                    </pre>
                  </div>
                </div>
              ) : (
                <>
                  {/* Header field diffs */}
                  <div>
                    <h3 className="mb-2 text-xs font-medium text-[#9ca3af]">
                      Header field comparison
                    </h3>
                    <div className="rounded-lg border border-white/[0.08] overflow-hidden">
                      <table className="w-full text-left border-collapse text-xs">
                        <thead>
                          <tr className="border-b border-white/[0.08] bg-[#0d0e10] text-[#6b7280]">
                            <th className="py-2 px-3">Field</th>
                            <th className="py-2 px-3">Ground truth</th>
                            <th className="py-2 px-3">Predicted</th>
                            <th className="py-2 px-3 text-right">Status</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/[0.06] font-mono tabular-nums">
                          {Object.entries(activeEval.field_diffs.header).map(
                            ([field, diff]) => (
                              <tr key={field}>
                                <td className="py-2 px-3 text-[#9ca3af]">
                                  {field}
                                </td>
                                <td className="py-2 px-3 text-[#f3f4f6]">
                                  {diff.ground_truth}
                                </td>
                                <td
                                  className={`py-2 px-3 ${
                                    diff.match
                                      ? "text-[#f3f4f6]"
                                      : "text-[#ef4444]"
                                  }`}
                                >
                                  {diff.predicted ?? "null"}
                                </td>
                                <td className="py-2 px-3 text-right">
                                  {diff.match ? (
                                    <span className="text-[#10b981]">Match</span>
                                  ) : (
                                    <span className="text-[#ef4444]">
                                      Mismatch
                                    </span>
                                  )}
                                </td>
                              </tr>
                            )
                          )}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  {/* Line-item Hungarian alignment */}
                  <div>
                    <h3 className="mb-2 text-xs font-medium text-[#9ca3af]">
                      Hungarian-aligned line items
                    </h3>
                    <div className="space-y-2">
                      {activeEval.field_diffs.line_items.map((row, idx) => (
                        <div
                          key={idx}
                          className={`rounded-lg border p-3 text-xs font-mono ${
                            row.status === "matched"
                              ? "border-white/[0.06] bg-[#0d0e10]"
                              : "border-[#ef4444]/30 bg-[#ef4444]/[0.04]"
                          }`}
                        >
                          <div className="flex items-center justify-between mb-1.5">
                            <span
                              className={
                                row.status === "matched"
                                  ? "text-[#10b981]"
                                  : "text-[#ef4444]"
                              }
                            >
                              {row.status}
                            </span>
                            <span className="text-[#6b7280] tabular-nums">
                              similarity {(row.match_score * 100).toFixed(0)}%
                            </span>
                          </div>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                            <div>
                              <span className="text-[#6b7280]">GT: </span>
                              <span className="text-[#f3f4f6]">
                                {row.gt_item
                                  ? `${row.gt_item.description} (${row.gt_item.quantity} × ${row.gt_item.unit_price} = ${row.gt_item.line_total})`
                                  : "—"}
                              </span>
                            </div>
                            <div>
                              <span className="text-[#6b7280]">Pred: </span>
                              <span
                                className={
                                  row.status === "matched"
                                    ? "text-[#f3f4f6]"
                                    : "text-[#ef4444]"
                                }
                              >
                                {row.pred_item
                                  ? `${row.pred_item.description} (${row.pred_item.quantity} × ${row.pred_item.unit_price} = ${row.pred_item.line_total})`
                                  : "omitted"}
                              </span>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </>
              )}
            </>
          ) : (
            <div className="flex items-center gap-2 text-xs text-[#6b7280]">
              <XCircle className="h-4 w-4" strokeWidth={1.5} />
              Select a document evaluation on the left to inspect diffs.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
