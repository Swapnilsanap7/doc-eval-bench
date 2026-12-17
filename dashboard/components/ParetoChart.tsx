"use client";

import React from "react";

export interface ParetoDatum {
  pipeline_name: string;
  model_id: string;
  paradigm: string;
  cost_per_1k_docs_usd: number;
  line_item_f1: number;
  p95_latency_ms: number;
  math_invariant_pass_rate: number;
}

interface ParetoChartProps {
  points: ParetoDatum[];
  selectedPipeline: string | null;
  onSelectPipeline: (name: string) => void;
}

const PIPELINE_LABELS: Record<string, string> = {
  docling_flash: "Docling + Flash",
  native_vlm: "Native VLM",
  open_vlm: "Open VLM",
  pymupdf_mini: "PyMuPDF + Mini",
};

export function ParetoChart({
  points,
  selectedPipeline,
  onSelectPipeline,
}: ParetoChartProps) {
  const width = 560;
  const height = 280;
  const pad = { top: 24, right: 32, bottom: 44, left: 54 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;

  const maxCost = Math.max(
    1.0,
    ...points.map((p) => p.cost_per_1k_docs_usd * 1.18)
  );
  const minF1 = Math.max(
    0.0,
    Math.min(0.5, ...points.map((p) => p.line_item_f1 - 0.08))
  );
  const maxF1 = 1.0;

  const xScale = (cost: number) =>
    pad.left + (cost / maxCost) * innerW;
  const yScale = (f1: number) =>
    pad.top + ((maxF1 - f1) / Math.max(0.01, maxF1 - minF1)) * innerH;

  // Compute Pareto frontier (ascending cost, strictly increasing F1)
  const sortedByCost = [...points].sort(
    (a, b) => a.cost_per_1k_docs_usd - b.cost_per_1k_docs_usd
  );
  const frontier: ParetoDatum[] = [];
  let bestF1 = -1;
  for (const pt of sortedByCost) {
    if (pt.line_item_f1 > bestF1) {
      frontier.push(pt);
      bestF1 = pt.line_item_f1;
    }
  }
  const frontierSet = new Set(frontier.map((p) => p.pipeline_name));
  const frontierPath =
    frontier.length > 1
      ? frontier
          .map(
            (p, idx) =>
              `${idx === 0 ? "M" : "L"} ${xScale(p.cost_per_1k_docs_usd).toFixed(1)} ${yScale(p.line_item_f1).toFixed(1)}`
          )
          .join(" ")
      : "";

  const yTicks = [minF1, (minF1 + 1.0) / 2, 0.85, 0.95, 1.0].filter(
    (v, i, arr) => v >= minF1 && v <= 1.0 && arr.indexOf(v) === i
  );
  const xTicks = [0, maxCost * 0.25, maxCost * 0.5, maxCost * 0.75, maxCost];

  return (
    <div className="rounded-xl border border-white/[0.08] bg-[#141619] p-5">
      <div className="mb-3 flex items-baseline justify-between gap-4">
        <div>
          <h2 className="text-sm font-medium text-[#f3f4f6]">
            Unit economics Pareto frontier
          </h2>
          <p className="text-xs text-[#9ca3af]">
            Cost per 1,000 documents vs. Hungarian Line-Item F1
          </p>
        </div>
        <span className="font-mono text-xs text-[#6b7280] tabular-nums">
          Dashed line = Pareto optimal
        </span>
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-auto overflow-visible"
        role="img"
        aria-label="Cost versus Line-Item F1 scatter chart"
      >
        {/* Y gridlines */}
        {yTicks.map((tick) => {
          const y = yScale(tick);
          return (
            <g key={`y-${tick}`}>
              <line
                x1={pad.left}
                x2={width - pad.right}
                y1={y}
                y2={y}
                stroke="rgba(255,255,255,0.06)"
                strokeWidth={1}
              />
              <text
                x={pad.left - 8}
                y={y + 3.5}
                textAnchor="end"
                className="fill-[#6b7280] font-mono text-[10px]"
              >
                {(tick * 100).toFixed(0)}%
              </text>
            </g>
          );
        })}

        {/* X gridlines */}
        {xTicks.map((tick, idx) => {
          const x = xScale(tick);
          return (
            <g key={`x-${idx}`}>
              <line
                x1={x}
                x2={x}
                y1={pad.top}
                y2={height - pad.bottom}
                stroke="rgba(255,255,255,0.06)"
                strokeWidth={1}
              />
              <text
                x={x}
                y={height - pad.bottom + 16}
                textAnchor="middle"
                className="fill-[#6b7280] font-mono text-[10px]"
              >
                ${tick.toFixed(2)}
              </text>
            </g>
          );
        })}

        {/* Axis labels */}
        <text
          x={pad.left + innerW / 2}
          y={height - 6}
          textAnchor="middle"
          className="fill-[#9ca3af] text-[11px]"
        >
          Cost / 1,000 docs (USD)
        </text>
        <text
          x={14}
          y={pad.top + innerH / 2}
          textAnchor="middle"
          transform={`rotate(-90 14 ${pad.top + innerH / 2})`}
          className="fill-[#9ca3af] text-[11px]"
        >
          Line-Item F1
        </text>

        {/* Pareto frontier line */}
        {frontierPath && (
          <path
            d={frontierPath}
            fill="none"
            stroke="#10b981"
            strokeOpacity={0.55}
            strokeWidth={1.5}
            strokeDasharray="4 4"
          />
        )}

        {/* Scatter nodes */}
        {points.map((pt) => {
          const cx = xScale(pt.cost_per_1k_docs_usd);
          const cy = yScale(pt.line_item_f1);
          const isFrontier = frontierSet.has(pt.pipeline_name);
          const isSelected = selectedPipeline === pt.pipeline_name;
          const label = PIPELINE_LABELS[pt.pipeline_name] ?? pt.pipeline_name;
          const alignLeft = cx > width - 140;

          return (
            <g
              key={pt.pipeline_name}
              onClick={() => onSelectPipeline(pt.pipeline_name)}
              className="cursor-pointer"
            >
              <circle
                cx={cx}
                cy={cy}
                r={isSelected ? 8 : 6}
                fill={isFrontier ? "#10b981" : "#6b7280"}
                fillOpacity={isSelected ? 1 : 0.85}
                stroke={isSelected ? "#f3f4f6" : "#0d0e10"}
                strokeWidth={isSelected ? 2 : 1.5}
              />
              <text
                x={alignLeft ? cx - 10 : cx + 10}
                y={cy - 6}
                textAnchor={alignLeft ? "end" : "start"}
                className="fill-[#f3f4f6] text-[11px] font-medium"
              >
                {label}
              </text>
              <text
                x={alignLeft ? cx - 10 : cx + 10}
                y={cy + 8}
                textAnchor={alignLeft ? "end" : "start"}
                className="fill-[#9ca3af] font-mono text-[10px]"
              >
                {(pt.line_item_f1 * 100).toFixed(1)}% · ${pt.cost_per_1k_docs_usd.toFixed(2)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
