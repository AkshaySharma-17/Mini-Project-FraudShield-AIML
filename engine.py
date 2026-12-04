import math
import os
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
)

from .schemas import (
    ArtifactFileStatus,
    AuditLogEntry,
    ConfusionMatrixData,
    EngineMode,
    EvaluationMetricsResponse,
    ReasonCode,
    RiskLevel,
    RiskTierCounts,
    SimulateTransactionRequest,
    SystemStatusResponse,
    ThresholdCurvePoint,
    TransactionRecord,
)


CHANNEL_LABELS = {
    "W": "Web Micro-Pay (W)",
    "C": "Digital Checkout (C)",
    "H": "Mobile Wallet (H)",
    "R": "Recurring / Subscription (R)",
    "S": "POS / Tap-to-Pay (S)",
}

CARD_PHONE_MAP = [
    "+1 (•••) •••-4829",
    "+1 (•••) •••-9104",
    "+1 (•••) •••-3372",
    "+1 (•••) •••-6518",
    "+1 (•••) •••-2095",
    "+1 (•••) •••-7741",
]


def _iforest_df_to_pct(df_scores: np.ndarray) -> np.ndarray:
    """Map IsolationForest decision_function (normal > 0, outlier < 0) to 0..100%."""
    logits = np.clip((df_scores - 0.02) * 22.0, -30.0, 30.0)
    probs = 1.0 / (1.0 + np.exp(logits))
    return np.round(probs * 100.0, 2)


def _compute_hybrid_score(
    xgb_prob: float,
    iforest_pct: float,
    failed_pin_attempts: int = 0,
) -> int:
    """Combine XGBoost probability and Isolation Forest anomaly score into 0..100 risk score."""
    base = 0.78 * (xgb_prob * 100.0) + 0.22 * iforest_pct
    if failed_pin_attempts > 4:
        base = max(base, 94.0)
    elif failed_pin_attempts >= 3:
        base = max(base, 58.0)
    return int(np.clip(round(base), 0, 100))


def _classify_risk(
    xgb_prob: float,
    final_risk_score: int,
    threshold: float,
    failed_pin_attempts: int = 0,
) -> Tuple[RiskLevel, str]:
    if failed_pin_attempts > 4 or xgb_prob >= threshold or final_risk_score >= 75:
        return "HIGH", "Flag Transaction & Trigger Security Response"
    if xgb_prob >= max(0.35, threshold * 0.55) or final_risk_score >= 42 or failed_pin_attempts >= 3:
        return "MEDIUM", "Request Additional Verification (OTP)"
    return "LOW", "Allow Transaction"


def _build_reason_codes(
    amount: float,
    card_mean_amt: float,
    amt_to_mean_ratio: float,
    amt_zscore: float,
    hour: int,
    time_since_last_txn_sec: float,
    txns_last_1hr: int,
    xgb_pct: float,
    iforest_pct: float,
    failed_pin_attempts: int,
    risk_level: RiskLevel,
) -> List[ReasonCode]:
    reasons: List[ReasonCode] = []

    if failed_pin_attempts > 4:
        reasons.append(
            ReasonCode(
                code="PIN_BREACH_GT_4",
                label="More than 4 consecutive incorrect PIN attempts",
                severity="critical",
                detail=f"{failed_pin_attempts} consecutive wrong PIN entries detected; automatic high-risk escalation & account protection lock triggered.",
            )
        )
    elif failed_pin_attempts >= 3:
        reasons.append(
            ReasonCode(
                code="PIN_RETRY_ELEVATED",
                label=f"{failed_pin_attempts} consecutive failed PIN attempts",
                severity="warning",
                detail="Elevated credential retry count prior to transaction authorization.",
            )
        )

    if amt_to_mean_ratio >= 3.0 or amt_zscore >= 2.2:
        reasons.append(
            ReasonCode(
                code="UNUSUAL_AMOUNT",
                label="Unusual amount vs. historical card average",
                severity="critical" if amt_to_mean_ratio >= 5.0 else "warning",
                detail=f"${amount:.2f} is {amt_to_mean_ratio:.1f}x the card historical mean (${card_mean_amt:.2f}).",
            )
        )

    if hour in (0, 1, 2, 3, 4, 5):
        reasons.append(
            ReasonCode(
                code="LATE_NIGHT_ACTIVITY",
                label="Late-night transaction window",
                severity="warning",
                detail=f"Transaction initiated at {hour:02d}:00 UTC, outside typical daytime behavioral hours.",
            )
        )

    if time_since_last_txn_sec <= 120 or txns_last_1hr >= 3:
        gap_txt = f"{int(time_since_last_txn_sec)}s since previous txn" if time_since_last_txn_sec < 3600 else f"{txns_last_1hr} txns/hr"
        reasons.append(
            ReasonCode(
                code="RAPID_VELOCITY",
                label="Rapid repeat transaction velocity",
                severity="critical" if time_since_last_txn_sec <= 45 or txns_last_1hr >= 5 else "warning",
                detail=f"High short-window cadence detected ({gap_txt}, {txns_last_1hr} txns in 1h).",
            )
        )

    if iforest_pct >= 65.0:
        reasons.append(
            ReasonCode(
                code="IFOREST_OUTLIER",
                label="Isolation Forest anomaly outlier",
                severity="critical" if iforest_pct >= 80.0 else "warning",
                detail=f"Unsupervised anomaly score {iforest_pct:.1f}% deviates from normal multi-feature transaction clusters.",
            )
        )

    if xgb_pct >= 55.0:
        reasons.append(
            ReasonCode(
                code="XGB_FRAUD_SIGNAL",
                label="Elevated XGBoost supervised fraud signal",
                severity="critical" if xgb_pct >= 80.0 else "warning",
                detail=f"Supervised classifier assigned {xgb_pct:.1f}% fraud probability across behavioral & timing features.",
            )
        )

    if not reasons:
        if risk_level == "LOW":
            reasons.append(
                ReasonCode(
                    code="BASELINE_NORMAL",
                    label="Within normal behavioral baseline",
                    severity="info",
                    detail=f"Amount (${amount:.2f}), timing ({hour:02d}:00 UTC), and velocity align with card history.",
                )
            )
        else:
            reasons.append(
                ReasonCode(
                    code="COMBINED_RISK_DRIFT",
                    label="Moderate combined behavioral & model drift",
                    severity="warning",
                    detail="Combined supervised and unsupervised scores warrant step-up verification.",
                )
            )

    return reasons


class FraudShieldEngine:
    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = Path(base_dir) if base_dir else Path(__file__).resolve().parent.parent
        self.models_dir = self.base_dir / "models"
        self.data_dir = self.base_dir / "data" / "processed"
        self.uploaded_dir = self.models_dir / "uploaded"
        self.uploaded_dir.mkdir(parents=True, exist_ok=True)

        self.xgb_model = None
        self.iforest_model = None
        self.scaler = None
        self.encoder = None
        self.feature_names: List[str] = []
        self.num_cols: List[str] = []
        self.cat_cols: List[str] = []
        self.optimal_threshold: float = 0.8135
        self.active_threshold: float = 0.8135

        self.X_test: Optional[pd.DataFrame] = None
        self.X_test_raw: Optional[pd.DataFrame] = None
        self.y_test: Optional[np.ndarray] = None
        self.test_xgb_probs: Optional[np.ndarray] = None
        self.test_iforest_pcts: Optional[np.ndarray] = None
        self.pr_auc: float = 0.0
        self.curve_points: List[ThresholdCurvePoint] = []
        self.micro_txns_count: int = 0

        self.model_loaded: bool = False
        self.dataset_loaded: bool = False
        self.mode: EngineMode = "mock"

        # Runtime state for accounts and audit log
        self.frozen_accounts: Dict[str, str] = {}  # card_account_id -> timestamp
        self.audit_log: List[AuditLogEntry] = []
        self.custom_transactions: List[TransactionRecord] = []
        self.raw_medians: Dict[str, float] = {}
        self.cat_defaults: Dict[str, str] = {}

        self.reload_artifacts()
        self._seed_initial_audit_log()

    def _artifact_path(self, rel_dir: Path, filename: str) -> Path:
        uploaded = self.uploaded_dir / filename
        if uploaded.exists():
            return uploaded
        return rel_dir / filename

    def reload_artifacts(self) -> None:
        self.model_loaded = False
        self.dataset_loaded = False

        xgb_path = self._artifact_path(self.models_dir, "xgb_model.joblib")
        ifo_path = self._artifact_path(self.models_dir, "iforest_model.joblib")
        sc_path = self._artifact_path(self.models_dir, "scaler.joblib")
        enc_path = self._artifact_path(self.models_dir, "encoder.joblib")
        fn_path = self._artifact_path(self.models_dir, "feature_names.joblib")
        bt_path = self._artifact_path(self.models_dir, "best_threshold.joblib")

        x_test_path = self._artifact_path(self.data_dir, "X_test.parquet")
        y_test_path = self._artifact_path(self.data_dir, "y_test.parquet")

        if all(p.exists() for p in [xgb_path, ifo_path, sc_path, enc_path, fn_path]):
            try:
                self.xgb_model = joblib.load(xgb_path)
                self.iforest_model = joblib.load(ifo_path)
                self.scaler = joblib.load(sc_path)
                self.encoder = joblib.load(enc_path)
                self.feature_names = list(joblib.load(fn_path))
                self.num_cols = list(self.scaler.feature_names_in_)
                self.cat_cols = list(self.encoder.feature_names_in_)
                if bt_path.exists():
                    self.optimal_threshold = float(joblib.load(bt_path))
                else:
                    self.optimal_threshold = 0.75
                self.active_threshold = self.optimal_threshold

                # Build fallback defaults from scaler means and encoder categories
                for idx, col in enumerate(self.num_cols):
                    self.raw_medians[col] = float(self.scaler.mean_[idx])
                for idx, col in enumerate(self.cat_cols):
                    cats = list(self.encoder.categories_[idx])
                    self.cat_defaults[col] = "MISSING" if "MISSING" in cats else str(cats[0])

                self.model_loaded = True
            except Exception as exc:
                print(f"[FraudShieldEngine] Failed loading models: {exc}")
                self.model_loaded = False

        if self.model_loaded and x_test_path.exists() and y_test_path.exists():
            try:
                X_df = pd.read_parquet(x_test_path)
                y_df = pd.read_parquet(y_test_path)
                y_arr = y_df["isFraud"].values.astype(int) if "isFraud" in y_df.columns else y_df.iloc[:, 0].values.astype(int)

                # Ensure exact feature column alignment
                X_df = X_df[self.feature_names]
                self.X_test = X_df
                self.y_test = y_arr

                # Precompute raw unscaled numeric view for display & reason codes
                raw_df = X_df.copy()
                raw_df[self.num_cols] = self.scaler.inverse_transform(X_df[self.num_cols])
                raw_df[self.cat_cols] = self.encoder.inverse_transform(X_df[self.cat_cols])
                self.X_test_raw = raw_df
                self.micro_txns_count = int((raw_df["TransactionAmt"] <= 25.0).sum())

                # Update raw medians from real test distribution for cleaner simulation defaults
                for col in self.num_cols:
                    self.raw_medians[col] = float(raw_df[col].median())

                # Precompute model predictions once in memory
                self.test_xgb_probs = self.xgb_model.predict_proba(X_df)[:, 1]
                ifo_df = self.iforest_model.decision_function(X_df)
                self.test_iforest_pcts = _iforest_df_to_pct(ifo_df)

                self.pr_auc = float(average_precision_score(y_arr, self.test_xgb_probs))
                self.curve_points = self._compute_curve_points(y_arr, self.test_xgb_probs)
                self.dataset_loaded = True
            except Exception as exc:
                print(f"[FraudShieldEngine] Failed loading test dataset: {exc}")
                self.dataset_loaded = False

        self.mode = "real" if (self.model_loaded and self.dataset_loaded) else "mock"

    def _compute_curve_points(self, y_true: np.ndarray, y_prob: np.ndarray) -> List[ThresholdCurvePoint]:
        thresholds = np.linspace(0.10, 0.95, 18)
        points: List[ThresholdCurvePoint] = []
        for t in thresholds:
            preds = (y_prob >= t).astype(int)
            p = float(precision_score(y_true, preds, zero_division=0))
            r = float(recall_score(y_true, preds, zero_division=0))
            f1 = float(f1_score(y_true, preds, zero_division=0))
            points.append(
                ThresholdCurvePoint(
                    threshold=round(float(t), 2),
                    precision=round(p, 4),
                    recall=round(r, 4),
                    f1=round(f1, 4),
                )
            )
        return points

    def _seed_initial_audit_log(self) -> None:
        now = datetime.now(timezone.utc)
        self.audit_log = [
            AuditLogEntry(
                id="AUD-1001",
                timestamp=(now - timedelta(minutes=14)).strftime("%Y-%m-%d %H:%M:%S UTC"),
                event_type="HIGH_RISK_FLAGGED",
                card_account_id="CRD-9680-W",
                transaction_id="TXN-894120",
                risk_score=88,
                actor="Hybrid Risk Engine",
                summary="Flagged high-velocity micro-transaction anomaly ($19.40, 8.2x baseline).",
            )
        ]

    def set_mode(self, mode: EngineMode) -> EngineMode:
        if mode == "real" and not self.model_loaded:
            self.mode = "mock"
        else:
            self.mode = mode
        return self.mode

    def get_status(self) -> SystemStatusResponse:
        artifacts = [
            ArtifactFileStatus(
                name="XGBoost Classifier",
                filename="xgb_model.joblib",
                loaded=self._artifact_path(self.models_dir, "xgb_model.joblib").exists() and self.model_loaded,
                detail="Supervised fraud classifier (scale_pos_weight balanced)",
            ),
            ArtifactFileStatus(
                name="Isolation Forest",
                filename="iforest_model.joblib",
                loaded=self._artifact_path(self.models_dir, "iforest_model.joblib").exists() and self.model_loaded,
                detail="Unsupervised anomaly detector (200 estimators)",
            ),
            ArtifactFileStatus(
                name="Feature Scaler",
                filename="scaler.joblib",
                loaded=self._artifact_path(self.models_dir, "scaler.joblib").exists() and self.model_loaded,
                detail=f"StandardScaler ({len(self.num_cols)} numeric features)" if self.model_loaded else "Not loaded",
            ),
            ArtifactFileStatus(
                name="Category Encoder",
                filename="encoder.joblib",
                loaded=self._artifact_path(self.models_dir, "encoder.joblib").exists() and self.model_loaded,
                detail=f"OrdinalEncoder ({len(self.cat_cols)} categorical features)" if self.model_loaded else "Not loaded",
            ),
            ArtifactFileStatus(
                name="Feature Schema",
                filename="feature_names.joblib",
                loaded=self._artifact_path(self.models_dir, "feature_names.joblib").exists() and self.model_loaded,
                detail=f"{len(self.feature_names)} aligned features" if self.model_loaded else "Not loaded",
            ),
            ArtifactFileStatus(
                name="Optimal Threshold",
                filename="best_threshold.joblib",
                loaded=self._artifact_path(self.models_dir, "best_threshold.joblib").exists() and self.model_loaded,
                detail=f"F1-optimal threshold = {self.optimal_threshold:.4f}",
            ),
            ArtifactFileStatus(
                name="Test Features",
                filename="X_test.parquet",
                loaded=self.dataset_loaded,
                detail=f"{len(self.X_test):,} rows" if self.dataset_loaded and self.X_test is not None else "Using synthetic fallback dataset",
            ),
            ArtifactFileStatus(
                name="Test Labels",
                filename="y_test.parquet",
                loaded=self.dataset_loaded,
                detail=f"{int(self.y_test.sum()):,} fraud labels" if self.dataset_loaded and self.y_test is not None else "Using synthetic fallback labels",
            ),
        ]

        return SystemStatusResponse(
            app_name="Fraud Shield",
            mode=self.mode,
            model_loaded=self.model_loaded,
            dataset_loaded=self.dataset_loaded,
            hybrid_engine_active=(self.mode == "real" and self.model_loaded),
            optimal_threshold=round(self.optimal_threshold, 4),
            active_threshold=round(self.active_threshold, 4),
            feature_count=len(self.feature_names) if self.feature_names else 30,
            test_dataset_rows=len(self.X_test) if self.dataset_loaded and self.X_test is not None else 2000,
            test_fraud_rows=int(self.y_test.sum()) if self.dataset_loaded and self.y_test is not None else 72,
            micro_txns_count=self.micro_txns_count if self.dataset_loaded else 1150,
            artifacts=artifacts,
            frozen_accounts=sorted(self.frozen_accounts.keys()),
            disclaimer="Academic ML Prototype • Public IEEE-CIS / Simulated Data • No Real Banking Execution",
        )

    def evaluate(self, threshold: Optional[float] = None) -> EvaluationMetricsResponse:
        thresh = float(threshold if threshold is not None else self.active_threshold)
        thresh = max(0.01, min(0.99, thresh))

        if self.mode == "real" and self.dataset_loaded and self.y_test is not None and self.test_xgb_probs is not None and self.test_iforest_pcts is not None:
            y_true = self.y_test
            y_prob = self.test_xgb_probs
            y_pred = (y_prob >= thresh).astype(int)

            tn, fp, fn, tp = confusion_matrix(y_true, y_pred).ravel()
            prec = float(precision_score(y_true, y_pred, zero_division=0))
            rec = float(recall_score(y_true, y_pred, zero_division=0))
            f1 = float(f1_score(y_true, y_pred, zero_division=0))

            hybrid_scores = np.clip(
                np.round(0.78 * (y_prob * 100.0) + 0.22 * self.test_iforest_pcts),
                0,
                100,
            )
            high_mask = (y_prob >= thresh) | (hybrid_scores >= 75)
            med_mask = (~high_mask) & ((y_prob >= max(0.35, thresh * 0.55)) | (hybrid_scores >= 42))
            low_mask = ~(high_mask | med_mask)

            return EvaluationMetricsResponse(
                mode="real",
                dataset_size=len(y_true),
                fraud_count=int(y_true.sum()),
                legit_count=int((y_true == 0).sum()),
                threshold=round(thresh, 4),
                optimal_threshold=round(self.optimal_threshold, 4),
                pr_auc=round(self.pr_auc, 4),
                precision=round(prec, 4),
                recall=round(rec, 4),
                f1_score=round(f1, 4),
                confusion_matrix=ConfusionMatrixData(tn=int(tn), fp=int(fp), fn=int(fn), tp=int(tp)),
                risk_tier_counts=RiskTierCounts(
                    low=int(low_mask.sum()),
                    medium=int(med_mask.sum()),
                    high=int(high_mask.sum()),
                ),
                curve_points=self.curve_points,
            )

        # Fallback / mock deterministic evaluation curve when artifacts are not attached
        rng = np.random.default_rng(42)
        n = 2000
        y_true = np.zeros(n, dtype=int)
        y_true[:72] = 1
        y_prob = np.concatenate([rng.beta(5.0, 1.4, 72), rng.beta(1.1, 8.5, n - 72)])
        y_pred = (y_prob >= thresh).astype(int)
        tn, fp, fn, tp = confusion_matrix(y_true, y_pred).ravel()
        prec = float(precision_score(y_true, y_pred, zero_division=0))
        rec = float(recall_score(y_true, y_pred, zero_division=0))
        f1 = float(f1_score(y_true, y_pred, zero_division=0))
        pr_auc = float(average_precision_score(y_true, y_prob))

        high_cnt = int((y_prob >= thresh).sum())
        med_cnt = int(((y_prob < thresh) & (y_prob >= thresh * 0.55)).sum())
        low_cnt = n - high_cnt - med_cnt

        return EvaluationMetricsResponse(
            mode="mock",
            dataset_size=n,
            fraud_count=72,
            legit_count=n - 72,
            threshold=round(thresh, 4),
            optimal_threshold=0.78,
            pr_auc=round(pr_auc, 4),
            precision=round(prec, 4),
            recall=round(rec, 4),
            f1_score=round(f1, 4),
            confusion_matrix=ConfusionMatrixData(tn=int(tn), fp=int(fp), fn=int(fn), tp=int(tp)),
            risk_tier_counts=RiskTierCounts(low=low_cnt, medium=med_cnt, high=high_cnt),
            curve_points=self._compute_curve_points(y_true, y_prob),
        )

    def _row_to_transaction(
        self,
        idx: int,
        row: pd.Series,
        xgb_prob: float,
        iforest_pct: float,
        truth: Optional[int],
        timestamp_str: str,
        threshold: float,
    ) -> TransactionRecord:
        amount = float(row.get("TransactionAmt", 12.5))
        card_id_num = int(abs(round(float(row.get("card1", 9680)))))
        channel = str(row.get("ProductCD", "W"))
        card_account_id = f"CRD-{card_id_num}-{channel}"
        card_network = str(row.get("card4", "visa"))
        if card_network == "MISSING":
            card_network = "visa"
        card_type = str(row.get("card6", "debit"))
        if card_type == "MISSING":
            card_type = "debit"
        device_type = str(row.get("DeviceType", "mobile"))
        if device_type == "MISSING":
            device_type = "mobile"

        hour = int(np.clip(round(float(row.get("hour", 14))), 0, 23))
        gap_sec = max(1.0, float(row.get("time_since_last_txn_sec", 3600.0)))
        txns_1hr = int(max(0, round(float(row.get("txns_last_1hr", 0)))))
        card_mean = max(1.0, float(row.get("card_mean_amt", amount)))
        ratio = max(0.05, float(row.get("amt_to_mean_ratio", amount / card_mean)))
        zscore = float(row.get("amt_zscore", 0.0))

        xgb_pct = round(xgb_prob * 100.0, 1)
        ifo_pct = round(float(iforest_pct), 1)
        final_score = _compute_hybrid_score(xgb_prob, ifo_pct, failed_pin_attempts=0)
        risk_level, action = _classify_risk(xgb_prob, final_score, threshold, failed_pin_attempts=0)

        reasons = _build_reason_codes(
            amount=amount,
            card_mean_amt=card_mean,
            amt_to_mean_ratio=ratio,
            amt_zscore=zscore,
            hour=hour,
            time_since_last_txn_sec=gap_sec,
            txns_last_1hr=txns_1hr,
            xgb_pct=xgb_pct,
            iforest_pct=ifo_pct,
            failed_pin_attempts=0,
            risk_level=risk_level,
        )

        phone_idx = card_id_num % len(CARD_PHONE_MAP)
        acct_status = "FROZEN" if card_account_id in self.frozen_accounts else "ACTIVE"

        return TransactionRecord(
            transaction_id=f"TXN-{890000 + idx}",
            timestamp=timestamp_str,
            amount=round(amount, 2),
            card_account_id=card_account_id,
            masked_phone=CARD_PHONE_MAP[phone_idx],
            channel=CHANNEL_LABELS.get(channel, channel),
            card_network=card_network.title(),
            card_type=card_type.title(),
            device_type=device_type.title(),
            hour=hour,
            time_since_last_txn_sec=round(gap_sec, 1),
            txns_last_1hr=txns_1hr,
            card_mean_amt=round(card_mean, 2),
            amt_to_mean_ratio=round(ratio, 2),
            failed_pin_attempts=0,
            xgboost_fraud_pct=xgb_pct,
            iforest_anomaly_pct=ifo_pct,
            final_risk_score=final_score,
            risk_level=risk_level,
            account_status=acct_status,
            suggested_action=action,
            reason_codes=reasons,
            ground_truth_fraud=int(truth) if truth is not None else None,
            source="test_dataset",
        )

    def sample_transactions(
        self,
        limit: int = 24,
        risk_filter: str = "all",
        micro_only: bool = False,
        threshold: Optional[float] = None,
    ) -> List[TransactionRecord]:
        thresh = float(threshold if threshold is not None else self.active_threshold)
        now = datetime.now(timezone.utc)

        # Refresh account status on custom simulated transactions
        custom_list: List[TransactionRecord] = []
        for tx in self.custom_transactions:
            tx_copy = tx.model_copy()
            tx_copy.account_status = "FROZEN" if tx_copy.card_account_id in self.frozen_accounts else "ACTIVE"
            if risk_filter == "all" or tx_copy.risk_level.lower() == risk_filter.lower():
                if not micro_only or tx_copy.amount <= 50.0:
                    custom_list.append(tx_copy)

        if self.mode == "real" and self.dataset_loaded and self.X_test_raw is not None and self.test_xgb_probs is not None and self.test_iforest_pcts is not None and self.y_test is not None:
            raw = self.X_test_raw
            probs = self.test_xgb_probs
            ifos = self.test_iforest_pcts
            y = self.y_test

            # Focus on realistic micro-transactions (<= $50) when micro_only, or curated blend emphasizing micro-txns
            amt_series = raw["TransactionAmt"].values
            base_mask = (amt_series <= 50.0) if micro_only else (amt_series <= 250.0)

            high_idx = np.where(base_mask & (probs >= thresh))[0]
            med_idx = np.where(base_mask & (probs >= max(0.38, thresh * 0.55)) & (probs < thresh))[0]
            low_idx = np.where(base_mask & (probs < 0.20))[0]

            rng = np.random.default_rng(2026)
            chosen_indices: List[int] = []

            rf = risk_filter.lower()
            if rf == "high":
                pool = high_idx
                if len(pool) > 0:
                    chosen_indices = list(rng.choice(pool, size=min(limit, len(pool)), replace=False))
            elif rf == "medium":
                pool = med_idx
                if len(pool) > 0:
                    chosen_indices = list(rng.choice(pool, size=min(limit, len(pool)), replace=False))
            elif rf == "low":
                pool = low_idx
                if len(pool) > 0:
                    chosen_indices = list(rng.choice(pool, size=min(limit, len(pool)), replace=False))
            else:
                n_high = min(max(4, limit // 4), len(high_idx))
                n_med = min(max(4, limit // 4), len(med_idx))
                n_low = min(limit - n_high - n_med, len(low_idx))
                if n_high > 0:
                    chosen_indices.extend(list(rng.choice(high_idx, size=n_high, replace=False)))
                if n_med > 0:
                    chosen_indices.extend(list(rng.choice(med_idx, size=n_med, replace=False)))
                if n_low > 0:
                    chosen_indices.extend(list(rng.choice(low_idx, size=n_low, replace=False)))
                rng.shuffle(chosen_indices)

            records: List[TransactionRecord] = []
            for offset, idx in enumerate(chosen_indices):
                idx_int = int(idx)
                ts = (now - timedelta(seconds=offset * 19 + 5)).strftime("%H:%M:%S UTC")
                rec = self._row_to_transaction(
                    idx=idx_int,
                    row=raw.iloc[idx_int],
                    xgb_prob=float(probs[idx_int]),
                    iforest_pct=float(ifos[idx_int]),
                    truth=int(y[idx_int]),
                    timestamp_str=ts,
                    threshold=thresh,
                )
                records.append(rec)

            combined = custom_list + records
            return combined[: max(limit, len(custom_list))]

        # Fallback mock stream if model/test data not attached
        return (custom_list + self._generate_mock_stream(limit, risk_filter, thresh))[: max(limit, len(custom_list))]

    def _generate_mock_stream(self, limit: int, risk_filter: str, threshold: float) -> List[TransactionRecord]:
        now = datetime.now(timezone.utc)
        templates = [
            (4.75, 6.20, 14, 18400, 0, "W", "visa", "debit", "mobile", 0.04, 11.2, 0),
            (12.99, 14.50, 18, 7200, 1, "H", "mastercard", "debit", "mobile", 0.08, 16.4, 0),
            (19.40, 2.50, 2, 34, 4, "C", "visa", "credit", "desktop", 0.91, 84.5, 1),
            (8.20, 4.10, 1, 210, 2, "W", "mastercard", "credit", "mobile", 0.56, 54.0, 0),
            (2.49, 3.80, 11, 43000, 0, "S", "visa", "debit", "mobile", 0.02, 7.8, 0),
            (24.95, 3.10, 3, 18, 6, "C", "american express", "credit", "desktop", 0.94, 89.2, 1),
            (15.00, 12.00, 23, 640, 2, "R", "discover", "debit", "desktop", 0.48, 49.6, 0),
            (6.50, 7.10, 16, 12500, 0, "W", "visa", "debit", "mobile", 0.05, 12.1, 0),
        ]
        results: List[TransactionRecord] = []
        for i in range(limit):
            tpl = templates[i % len(templates)]
            amt, mean_amt, hr, gap, tx1h, ch, net, ctype, dev, xprob, ipct, truth = tpl
            ratio = round(amt / mean_amt, 2)
            score = _compute_hybrid_score(xprob, ipct, 0)
            rlevel, action = _classify_risk(xprob, score, threshold, 0)
            if risk_filter != "all" and rlevel.lower() != risk_filter.lower():
                continue
            cid = f"CRD-{4120 + (i * 137) % 5000}-{ch}"
            reasons = _build_reason_codes(
                amount=amt,
                card_mean_amt=mean_amt,
                amt_to_mean_ratio=ratio,
                amt_zscore=(amt - mean_amt) / max(1.0, mean_amt * 0.4),
                hour=hr,
                time_since_last_txn_sec=float(gap),
                txns_last_1hr=tx1h,
                xgb_pct=round(xprob * 100.0, 1),
                iforest_pct=ipct,
                failed_pin_attempts=0,
                risk_level=rlevel,
            )
            results.append(
                TransactionRecord(
                    transaction_id=f"TXN-SIM-{1010 + i}",
                    timestamp=(now - timedelta(seconds=i * 22 + 4)).strftime("%H:%M:%S UTC"),
                    amount=amt,
                    card_account_id=cid,
                    masked_phone=CARD_PHONE_MAP[i % len(CARD_PHONE_MAP)],
                    channel=CHANNEL_LABELS.get(ch, ch),
                    card_network=net.title(),
                    card_type=ctype.title(),
                    device_type=dev.title(),
                    hour=hr,
                    time_since_last_txn_sec=float(gap),
                    txns_last_1hr=tx1h,
                    card_mean_amt=mean_amt,
                    amt_to_mean_ratio=ratio,
                    failed_pin_attempts=0,
                    xgboost_fraud_pct=round(xprob * 100.0, 1),
                    iforest_anomaly_pct=ipct,
                    final_risk_score=score,
                    risk_level=rlevel,
                    account_status="FROZEN" if cid in self.frozen_accounts else "ACTIVE",
                    suggested_action=action,
                    reason_codes=reasons,
                    ground_truth_fraud=truth,
                    source="mock_stream",
                )
            )
        return results

    def score_simulated_transaction(self, req: SimulateTransactionRequest) -> TransactionRecord:
        thresh = float(req.threshold if req.threshold is not None else self.active_threshold)
        now = datetime.now(timezone.utc)

        amt = float(req.amount)
        card_mean = max(0.5, float(req.card_mean_amt))
        card_std = max(1.0, card_mean * 0.45)
        ratio = amt / (card_mean + 1.0)
        zscore = (amt - card_mean) / (card_std + 1.0)
        is_night = 1 if req.hour in (0, 1, 2, 3, 4, 5) else 0

        if self.mode == "real" and self.model_loaded and self.scaler is not None and self.encoder is not None:
            raw_row: Dict[str, object] = {}
            for col in self.num_cols:
                raw_row[col] = self.raw_medians.get(col, 0.0)
            for col in self.cat_cols:
                raw_row[col] = self.cat_defaults.get(col, "MISSING")

            # Override user-controlled behavioral, amount, timing, and velocity features
            overrides_num = {
                "TransactionAmt": amt,
                "log_amt": math.log1p(amt),
                "hour": float(req.hour),
                "day_of_week": float(req.day_of_week),
                "is_night": float(is_night),
                "card_mean_amt": card_mean,
                "card_std_amt": card_std,
                "amt_to_mean_ratio": ratio,
                "amt_zscore": zscore,
                "time_since_last_txn_sec": float(req.time_since_last_txn_sec),
                "txns_last_1hr": float(req.txns_last_1hr),
                "txns_last_24hr": float(max(req.txns_last_24hr, req.txns_last_1hr)),
            }
            for k, v in overrides_num.items():
                if k in raw_row:
                    raw_row[k] = v

            overrides_cat = {
                "ProductCD": req.channel,
                "card4": req.card_network.lower(),
                "card6": req.card_type.lower(),
                "DeviceType": req.device_type.lower(),
            }
            for k, v in overrides_cat.items():
                if k in raw_row:
                    raw_row[k] = v

            df_in = pd.DataFrame([raw_row])[self.feature_names].copy()
            df_in[self.cat_cols] = self.encoder.transform(df_in[self.cat_cols].astype(str))
            df_in[self.num_cols] = self.scaler.transform(df_in[self.num_cols].astype(float))

            xgb_prob = float(self.xgb_model.predict_proba(df_in)[:, 1][0])
            ifo_df = self.iforest_model.decision_function(df_in)
            iforest_pct = float(_iforest_df_to_pct(ifo_df)[0])
        else:
            # Heuristic mock scoring when models are not attached or mock mode is active
            score_signal = 0.05
            if ratio >= 3.0:
                score_signal += min(0.45, (ratio - 1.5) * 0.08)
            if is_night:
                score_signal += 0.16
            if req.time_since_last_txn_sec <= 90:
                score_signal += 0.25
            if req.txns_last_1hr >= 3:
                score_signal += 0.18
            xgb_prob = float(np.clip(score_signal, 0.02, 0.97))
            iforest_pct = float(np.clip(xgb_prob * 90.0 + (12.0 if is_night else 0.0), 5.0, 96.0))

        xgb_pct = round(xgb_prob * 100.0, 1)
        ifo_pct = round(iforest_pct, 1)
        final_score = _compute_hybrid_score(xgb_prob, ifo_pct, failed_pin_attempts=req.failed_pin_attempts)
        risk_level, action = _classify_risk(xgb_prob, final_score, thresh, failed_pin_attempts=req.failed_pin_attempts)

        reasons = _build_reason_codes(
            amount=amt,
            card_mean_amt=card_mean,
            amt_to_mean_ratio=round(amt / card_mean, 2),
            amt_zscore=zscore,
            hour=req.hour,
            time_since_last_txn_sec=req.time_since_last_txn_sec,
            txns_last_1hr=req.txns_last_1hr,
            xgb_pct=xgb_pct,
            iforest_pct=ifo_pct,
            failed_pin_attempts=req.failed_pin_attempts,
            risk_level=risk_level,
        )

        card_acct = req.card_account_id or f"CRD-{random.randint(3100, 9899)}-{req.channel}"
        txn_id = f"TXN-{uuid.uuid4().hex[:6].upper()}"
        phone_idx = sum(ord(c) for c in card_acct) % len(CARD_PHONE_MAP)

        if req.failed_pin_attempts > 4:
            self.audit_log.insert(
                0,
                AuditLogEntry(
                    id=f"AUD-{uuid.uuid4().hex[:5].upper()}",
                    timestamp=now.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    event_type="PIN_LOCKOUT_TRIGGER",
                    card_account_id=card_acct,
                    transaction_id=txn_id,
                    risk_score=final_score,
                    actor="PIN Guard + Hybrid Engine",
                    summary=f"{req.failed_pin_attempts} consecutive incorrect PIN attempts (>4 rule). Elevated to HIGH risk and initiated automated security response.",
                ),
            )
        elif risk_level == "HIGH":
            self.audit_log.insert(
                0,
                AuditLogEntry(
                    id=f"AUD-{uuid.uuid4().hex[:5].upper()}",
                    timestamp=now.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    event_type="HIGH_RISK_FLAGGED",
                    card_account_id=card_acct,
                    transaction_id=txn_id,
                    risk_score=final_score,
                    actor="Hybrid Risk Engine",
                    summary=f"Flagged simulated ${amt:.2f} transaction (Risk {final_score}/100, XGB {xgb_pct}%, IF {ifo_pct}%).",
                ),
            )

        record = TransactionRecord(
            transaction_id=txn_id,
            timestamp=now.strftime("%H:%M:%S UTC"),
            amount=round(amt, 2),
            card_account_id=card_acct,
            masked_phone=CARD_PHONE_MAP[phone_idx],
            channel=CHANNEL_LABELS.get(req.channel, req.channel),
            card_network=req.card_network.title(),
            card_type=req.card_type.title(),
            device_type=req.device_type.title(),
            hour=req.hour,
            time_since_last_txn_sec=round(req.time_since_last_txn_sec, 1),
            txns_last_1hr=req.txns_last_1hr,
            card_mean_amt=round(card_mean, 2),
            amt_to_mean_ratio=round(amt / card_mean, 2),
            failed_pin_attempts=req.failed_pin_attempts,
            xgboost_fraud_pct=xgb_pct,
            iforest_anomaly_pct=ifo_pct,
            final_risk_score=final_score,
            risk_level=risk_level,
            account_status="FROZEN" if card_acct in self.frozen_accounts else "ACTIVE",
            suggested_action=action,
            reason_codes=reasons,
            ground_truth_fraud=None,
            source="simulator",
        )
        self.custom_transactions.insert(0, record)
        self.custom_transactions = self.custom_transactions[:30]
        return record

    def freeze_account(
        self,
        card_account_id: str,
        transaction_id: Optional[str],
        reason: str,
        risk_score: Optional[int],
        triggered_by: str,
    ) -> AuditLogEntry:
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self.frozen_accounts[card_account_id] = now_str

        for tx in self.custom_transactions:
            if tx.card_account_id == card_account_id:
                tx.account_status = "FROZEN"

        entry = AuditLogEntry(
            id=f"AUD-{uuid.uuid4().hex[:5].upper()}",
            timestamp=now_str,
            event_type="ACCOUNT_FROZEN",
            card_account_id=card_account_id,
            transaction_id=transaction_id,
            risk_score=risk_score,
            actor=triggered_by,
            summary=f"Account {card_account_id} placed under FROZEN (Security Lock). Reason: {reason}",
        )
        self.audit_log.insert(0, entry)
        return entry

    def unfreeze_account(self, card_account_id: str, verified_by: str) -> AuditLogEntry:
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self.frozen_accounts.pop(card_account_id, None)

        for tx in self.custom_transactions:
            if tx.card_account_id == card_account_id:
                tx.account_status = "ACTIVE"

        entry = AuditLogEntry(
            id=f"AUD-{uuid.uuid4().hex[:5].upper()}",
            timestamp=now_str,
            event_type="ACCOUNT_UNFROZEN",
            card_account_id=card_account_id,
            actor=verified_by,
            summary=f"Identity verified / Demo reset completed. Account {card_account_id} restored to ACTIVE.",
        )
        self.audit_log.insert(0, entry)
        return entry

    def log_call_completed(self, card_account_id: str, transaction_id: Optional[str], risk_score: Optional[int]) -> AuditLogEntry:
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        entry = AuditLogEntry(
            id=f"AUD-{uuid.uuid4().hex[:5].upper()}",
            timestamp=now_str,
            event_type="AI_CALL_COMPLETED",
            card_account_id=card_account_id,
            transaction_id=transaction_id,
            risk_score=risk_score,
            actor="Automated Voice Alert System",
            summary=f"Outbound AI fraud alert call completed for {card_account_id}; customer notified of protective lock.",
        )
        self.audit_log.insert(0, entry)
        return entry
