from typing import List, Literal, Optional
from pydantic import BaseModel, Field


RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]
AccountStatus = Literal["ACTIVE", "FROZEN"]
EngineMode = Literal["real"]


class ReasonCode(BaseModel):
    code: str
    label: str
    severity: Literal["info", "warning", "critical"]
    detail: str


class TransactionRecord(BaseModel):
    transaction_id: str
    timestamp: str
    amount: float
    card_account_id: str
    masked_phone: str
    channel: str
    card_network: str
    card_type: str
    device_type: str
    hour: int
    time_since_last_txn_sec: float
    txns_last_1hr: int
    card_mean_amt: float
    amt_to_mean_ratio: float
    failed_pin_attempts: int = 0
    xgboost_fraud_pct: float
    iforest_anomaly_pct: float
    final_risk_score: int
    risk_level: RiskLevel
    account_status: AccountStatus
    suggested_action: str
    reason_codes: List[ReasonCode]
    ground_truth_fraud: Optional[int] = None
    source: Literal["test_dataset", "simulator"] = "test_dataset"


class SimulateTransactionRequest(BaseModel):
    amount: float = Field(..., ge=0.01, le=50000.0)
    card_mean_amt: float = Field(25.0, ge=0.5, le=10000.0)
    hour: int = Field(14, ge=0, le=23)
    day_of_week: int = Field(2, ge=0, le=6)
    time_since_last_txn_sec: float = Field(3600.0, ge=0.0, le=999999.0)
    txns_last_1hr: int = Field(0, ge=0, le=50)
    txns_last_24hr: int = Field(1, ge=0, le=200)
    failed_pin_attempts: int = Field(0, ge=0, le=6)
    channel: str = "W"
    card_network: str = "visa"
    card_type: str = "debit"
    device_type: str = "mobile"
    card_account_id: Optional[str] = None
    threshold: Optional[float] = Field(None, ge=0.01, le=0.99)


class FreezeAccountRequest(BaseModel):
    card_account_id: str
    transaction_id: Optional[str] = None
    reason: str = "Automated Fraud Shield high-risk protection lock"
    risk_score: Optional[int] = None
    triggered_by: str = "Automated AI Voice & Risk Engine"


class UnfreezeAccountRequest(BaseModel):
    card_account_id: str
    verified_by: str = "Operator Demo Reset / Identity Verified"


class AuditLogEntry(BaseModel):
    id: str
    timestamp: str
    event_type: Literal["ACCOUNT_FROZEN", "ACCOUNT_UNFROZEN", "AI_CALL_COMPLETED", "HIGH_RISK_FLAGGED", "PIN_LOCKOUT_TRIGGER"]
    card_account_id: str
    transaction_id: Optional[str] = None
    risk_score: Optional[int] = None
    actor: str
    summary: str


class ConfusionMatrixData(BaseModel):
    tn: int
    fp: int
    fn: int
    tp: int


class ThresholdCurvePoint(BaseModel):
    threshold: float
    precision: float
    recall: float
    f1: float


class RiskTierCounts(BaseModel):
    low: int
    medium: int
    high: int


class EvaluationMetricsResponse(BaseModel):
    mode: EngineMode
    dataset_size: int
    fraud_count: int
    legit_count: int
    threshold: float
    optimal_threshold: float
    pr_auc: float
    precision: float
    recall: float
    f1_score: float
    confusion_matrix: ConfusionMatrixData
    risk_tier_counts: RiskTierCounts
    curve_points: List[ThresholdCurvePoint]


class ArtifactFileStatus(BaseModel):
    name: str
    filename: str
    loaded: bool
    detail: str


class SystemStatusResponse(BaseModel):
    app_name: str
    mode: EngineMode
    model_loaded: bool
    dataset_loaded: bool
    hybrid_engine_active: bool
    optimal_threshold: float
    active_threshold: float
    feature_count: int
    test_dataset_rows: int
    test_fraud_rows: int
    micro_txns_count: int
    artifacts: List[ArtifactFileStatus]
    frozen_accounts: List[str]
    error: Optional[str] = None
    disclaimer: str


class ModeSwitchRequest(BaseModel):
    mode: EngineMode
