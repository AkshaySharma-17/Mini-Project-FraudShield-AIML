export type RiskLevel = "LOW" | "MEDIUM" | "HIGH";
export type AccountStatus = "ACTIVE" | "FROZEN";
export type EngineMode = "real";

export interface ReasonCode {
  code: string;
  label: string;
  severity: "info" | "warning" | "critical";
  detail: string;
}

export interface TransactionRecord {
  transaction_id: string;
  timestamp: string;
  amount: number;
  card_account_id: string;
  masked_phone: string;
  channel: string;
  card_network: string;
  card_type: string;
  device_type: string;
  hour: number;
  time_since_last_txn_sec: number;
  txns_last_1hr: number;
  card_mean_amt: number;
  amt_to_mean_ratio: number;
  failed_pin_attempts: number;
  xgboost_fraud_pct: number;
  iforest_anomaly_pct: number;
  final_risk_score: number;
  risk_level: RiskLevel;
  account_status: AccountStatus;
  suggested_action: string;
  reason_codes: ReasonCode[];
  ground_truth_fraud: number | null;
  source: "test_dataset" | "simulator";
}

export interface SimulateTransactionRequest {
  amount: number;
  card_mean_amt: number;
  hour: number;
  day_of_week: number;
  time_since_last_txn_sec: number;
  txns_last_1hr: number;
  txns_last_24hr: number;
  failed_pin_attempts: number;
  channel: string;
  card_network: string;
  card_type: string;
  device_type: string;
  card_account_id?: string;
  threshold?: number;
}

export interface AuditLogEntry {
  id: string;
  timestamp: string;
  event_type:
    | "ACCOUNT_FROZEN"
    | "ACCOUNT_UNFROZEN"
    | "AI_CALL_COMPLETED"
    | "HIGH_RISK_FLAGGED"
    | "PIN_LOCKOUT_TRIGGER";
  card_account_id: string;
  transaction_id?: string | null;
  risk_score?: number | null;
  actor: string;
  summary: string;
}

export interface ConfusionMatrixData {
  tn: number;
  fp: number;
  fn: number;
  tp: number;
}

export interface ThresholdCurvePoint {
  threshold: number;
  precision: number;
  recall: number;
  f1: number;
}

export interface RiskTierCounts {
  low: number;
  medium: number;
  high: number;
}

export interface EvaluationMetricsResponse {
  mode: EngineMode;
  dataset_size: number;
  fraud_count: number;
  legit_count: number;
  threshold: number;
  optimal_threshold: number;
  pr_auc: number;
  precision: number;
  recall: number;
  f1_score: number;
  confusion_matrix: ConfusionMatrixData;
  risk_tier_counts: RiskTierCounts;
  curve_points: ThresholdCurvePoint[];
}

export interface ArtifactFileStatus {
  name: string;
  filename: string;
  loaded: boolean;
  detail: string;
}

export interface SystemStatusResponse {
  app_name: string;
  mode: EngineMode;
  model_loaded: boolean;
  dataset_loaded: boolean;
  hybrid_engine_active: boolean;
  optimal_threshold: number;
  active_threshold: number;
  feature_count: number;
  test_dataset_rows: number;
  test_fraud_rows: number;
  micro_txns_count: number;
  artifacts: ArtifactFileStatus[];
  frozen_accounts: string[];
  error?: string | null;
  disclaimer: string;
}
