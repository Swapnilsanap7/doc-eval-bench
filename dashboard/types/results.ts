export interface LeaderboardRow {
  pipeline_name: string;
  model_id: string;
  paradigm: string;
  parser_backend: string;
  count: number;
  line_item_f1: number;
  critical_exact_match: number;
  schema_valid_first_pass: number;
  schema_valid_final: number;
  math_invariant_pass_rate: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  mean_parse_latency_ms: number;
  mean_llm_latency_ms: number;
  total_cost_usd: number;
  cost_per_1k_docs_usd: number;
}

export interface TierSummary {
  count: number;
  line_item_f1: number;
  critical_exact_match: number;
  schema_valid_first_pass: number;
  schema_valid_final: number;
  math_invariant_pass_rate: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  mean_parse_latency_ms: number;
  mean_llm_latency_ms: number;
  cost_per_1k_docs_usd: number;
}

export interface HeaderDiff {
  ground_truth: string;
  predicted: string | null;
  match: boolean;
  similarity?: number;
}

export interface LineItemRecord {
  description: string;
  quantity: string;
  unit_price: string;
  line_total: string;
}

export interface LineItemDiff {
  gt_item: LineItemRecord | null;
  pred_item: LineItemRecord | null;
  match_score: number;
  status: "matched" | "partial" | "missing" | "extra";
}

export interface MathDiagnostics {
  items_sum?: string;
  subtotal?: string;
  discount_amount?: string;
  tax_amount?: string;
  grand_total?: string;
  expected_grand_total?: string;
  subtotal_delta?: string;
  grand_total_delta?: string;
  subtotal_ok?: boolean;
  total_ok?: boolean;
  math_invariant_passed: boolean;
  error?: string;
}

export interface EvaluationRecord {
  run_id: string;
  created_at: string;
  run_mode: string;
  pass_idx: number;
  doc_id: string;
  tier: number;
  tier_name: string;
  is_canary: boolean;
  pipeline_name: string;
  paradigm: string;
  model_id: string;
  extracted_context_chars: number;
  ground_truth: Record<string, unknown>;
  prediction: Record<string, unknown> | null;
  score: {
    schema_valid_first_pass: boolean;
    schema_valid_after_retry: boolean;
    schema_valid_final: boolean;
    critical_exact_match_rate: number;
    vendor_similarity: number;
    line_item_precision: number;
    line_item_recall: number;
    line_item_f1: number;
    math_invariant_passed: boolean;
  };
  telemetry: {
    latency_ms: number;
    parse_latency_ms: number;
    llm_latency_ms: number;
    validate_latency_ms: number;
    input_tokens: number;
    output_tokens: number;
    estimated_cost_usd: number;
    parser_backend: string;
    error: string | null;
  };
  field_diffs: {
    header: Record<string, HeaderDiff>;
    math_diagnostics: MathDiagnostics;
    line_items: LineItemDiff[];
  };
}

export interface PostMortemItem {
  id: string;
  title: string;
  pattern: string;
  root_cause: string;
  fix: string;
}

export interface BenchmarkResults {
  run_id: string;
  generated_at: string;
  run_mode: string;
  pricing_version: string;
  dataset: {
    total_docs: number;
    passes: number;
    total_evaluations: number;
    tiers: Array<{ tier: number; name: string }>;
  };
  leaderboard: LeaderboardRow[];
  tier_matrix: Record<string, Record<string, TierSummary>>;
  pareto_points: Array<{
    pipeline_name: string;
    model_id: string;
    paradigm: string;
    cost_per_1k_docs_usd: number;
    line_item_f1: number;
    p95_latency_ms: number;
    math_invariant_pass_rate: number;
  }>;
  post_mortem: PostMortemItem[];
  evaluations: EvaluationRecord[];
}
