import math
import os
import random
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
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
        self.load_error: Optional[str] = None
        self.mode: EngineMode = "real"

        # Runtime state for accounts and audit log
        self.frozen_accounts: Dict[str, str] = {}  # card_account_id -> timestamp
        self.audit_log: List[AuditLogEntry] = []
        self.custom_transactions: List[TransactionRecord] = []
        self.raw_medians: Dict[str, float] = {}
        self.cat_defaults: Dict[str, str] = {}

        self.reload_artifacts()

    def _artifact_path(self, rel_dir: Path, filename: str) -> Path:
        uploaded = self.uploaded_dir / filename
        if uploaded.exists():
            return uploaded
        return rel_dir / filename

    def reload_artifacts(self) -> None:
        self.model_loaded = False
        self.dataset_loaded = False
        self.load_error = None

        xgb_path = self._artifact_path(self.models_dir, "xgb_model.joblib")
        ifo_path = self._artifact_path(self.models_dir, "iforest_model.joblib")
        sc_path = self._artifact_path(self.models_dir, "scaler.joblib")
        enc_path = self._artifact_path(self.models_dir, "encoder.joblib")
        fn_path = self._artifact_path(self.models_dir, "feature_names.joblib")
        bt_path = self._artifact_path(self.models_dir, "best_threshold.joblib")

        x_test_path = self._artifact_path(self.data_dir, "X_test.parquet")
        y_test_path = self._artifact_path(self.data_dir, "y_test.parquet")

        required_paths = [
            xgb_path,
            ifo_path,
            sc_path,
            enc_path,
            fn_path,
            bt_path,
            x_test_path,
            y_test_path,
        ]
        missing = [str(p.relative_to(self.base_dir)) for p in required_paths if not p.exists()]
        if missing:
            self.load_error = f"Missing required model or dataset artifact(s): {', '.join(missing)}"
            return

        try:
            self.xgb_model = joblib.load(xgb_path)
            self.iforest_model = joblib.load(ifo_path)
            self.scaler = joblib.load(sc_path)
            self.encoder = joblib.load(enc_path)
            self.feature_names = list(joblib.load(fn_path))
            self.num_cols = list(self.scaler.feature_names_in_)
            self.cat_cols = list(self.encoder.feature_names_in_)
            self.optimal_threshold = float(joblib.load(bt_path))
            self.active_threshold = self.optimal_threshold
            self.model_loaded = True
        except Exception as exc:
            self.load_error = f"Failed loading trained model artifacts: {exc}"
            self.model_loaded = False
            return

        try:
            X_df = pd.read_parquet(x_test_path)
            y_df = pd.read_parquet(y_test_path)
            y_arr = y_df["isFraud"].values.astype(int) if "isFraud" in y_df.columns else y_df.iloc[:, 0].values.astype(int)

            # Ensure exact feature column alignment
            X_df = X_df[self.feature_names]
            self.X_test = X_df
            self.y_test = y_arr

            # Inverse-transform numeric and categorical columns from X_test.parquet
            raw_df = X_df.copy()
            raw_df[self.num_cols] = self.scaler.inverse_transform(X_df[self.num_cols])
            raw_df[self.cat_cols] = self.encoder.inverse_transform(X_df[self.cat_cols])
            self.X_test_raw = raw_df
            self.micro_txns_count = int((raw_df["TransactionAmt"] <= 25.0).sum())

            # Store dataset medians and modal categories for simulator baseline context
            for col in self.num_cols:
                self.raw_medians[col] = float(raw_df[col].median())
            for col in self.cat_cols:
                self.cat_defaults[col] = str(raw_df[col].mode().iloc[0])

            # Precompute full-dataset predictions for threshold/PR-AUC evaluation
            self.test_xgb_probs = self.xgb_model.predict_proba(X_df)[:, 1]
            ifo_df = self.iforest_model.decision_function(X_df)
            self.test_iforest_pcts = _iforest_df_to_pct(ifo_df)

            self.pr_auc = float(average_precision_score(y_arr, self.test_xgb_probs))
            self.curve_points = self._compute_curve_points(y_arr, self.test_xgb_probs)
            self.dataset_loaded = True
        except Exception as exc:
            self.load_error = f"Failed loading or scoring X_test.parquet: {exc}"
            self.dataset_loaded = False

    def _ensure_ready(self) -> None:
        if not (self.model_loaded and self.dataset_loaded and self.X_test is not None and self.y_test is not None):
            raise RuntimeError(
                self.load_error
                or "Trained model artifacts (xgb_model.joblib, iforest_model.joblib) or test dataset (X_test.parquet) are not loaded."
            )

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

    def set_mode(self, mode: EngineMode) -> EngineMode:
        self._ensure_ready()
        self.mode = "real"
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
                detail=f"{len(self.X_test):,} rows" if self.dataset_loaded and self.X_test is not None else (self.load_error or "Not loaded"),
            ),
            ArtifactFileStatus(
                name="Test Labels",
                filename="y_test.parquet",
                loaded=self.dataset_loaded,
                detail=f"{int(self.y_test.sum()):,} fraud labels" if self.dataset_loaded and self.y_test is not None else (self.load_error or "Not loaded"),
            ),
        ]

        return SystemStatusResponse(
            app_name="Fraud Shield",
            mode=self.mode,
            model_loaded=self.model_loaded,
            dataset_loaded=self.dataset_loaded,
            hybrid_engine_active=(self.model_loaded and self.dataset_loaded),
            optimal_threshold=round(self.optimal_threshold, 4),
            active_threshold=round(self.active_threshold, 4),
            feature_count=len(self.feature_names),
            test_dataset_rows=len(self.X_test) if self.dataset_loaded and self.X_test is not None else 0,
            test_fraud_rows=int(self.y_test.sum()) if self.dataset_loaded and self.y_test is not None else 0,
            micro_txns_count=self.micro_txns_count if self.dataset_loaded else 0,
            artifacts=artifacts,
            frozen_accounts=sorted(self.frozen_accounts.keys()),
            error=self.load_error,
            disclaimer="Academic ML Prototype • IEEE-CIS Processed Test Dataset",
        )

    def evaluate(self, threshold: Optional[float] = None) -> EvaluationMetricsResponse:
        self._ensure_ready()
        thresh = float(threshold if threshold is not None else self.active_threshold)
        thresh = max(0.01, min(0.99, thresh))

        assert self.y_test is not None and self.test_xgb_probs is not None and self.test_iforest_pcts is not None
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

    def _row_to_transaction(
        self,
        idx: int,
        row: pd.Series,
        xgb_prob: float,
        iforest_pct: float,
        truth: Optional[int],
        threshold: float,
    ) -> TransactionRecord:
        amount = float(row["TransactionAmt"])
        card_id_num = int(abs(round(float(row["card1"]))))
        channel = str(row["ProductCD"])
        card_account_id = f"CRD-{card_id_num}-{channel}"

        raw_network = str(row["card4"])
        card_network = "N/A" if raw_network == "MISSING" else raw_network.title()
        raw_type = str(row["card6"])
        card_type = "N/A" if raw_type == "MISSING" else raw_type.title()
        raw_device = str(row["DeviceType"])
        device_type = "N/A" if raw_device == "MISSING" else raw_device.title()

        hour = int(np.clip(round(float(row["hour"])), 0, 23))
        day_of_week = int(np.clip(round(float(row["day_of_week"])), 0, 6))
        gap_sec = max(0.0, float(row["time_since_last_txn_sec"]))
        txns_1hr = int(max(0, round(float(row["txns_last_1hr"]))))
        card_mean = max(0.01, float(row["card_mean_amt"]))
        ratio = max(0.0, float(row["amt_to_mean_ratio"]))
        zscore = float(row["amt_zscore"])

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

        acct_status = "FROZEN" if card_account_id in self.frozen_accounts else "ACTIVE"

        return TransactionRecord(
            transaction_id=f"ROW-{idx}",
            timestamp=f"Day {day_of_week} • {hour:02d}:00 UTC",
            amount=round(amount, 2),
            card_account_id=card_account_id,
            masked_phone=f"Card #{card_id_num} (Alert Line)",
            channel=CHANNEL_LABELS.get(channel, channel),
            card_network=card_network,
            card_type=card_type,
            device_type=device_type,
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
        self._ensure_ready()
        thresh = float(threshold if threshold is not None else self.active_threshold)

        assert (
            self.X_test is not None
            and self.X_test_raw is not None
            and self.test_xgb_probs is not None
            and self.y_test is not None
        )
        raw_amt = self.X_test_raw["TransactionAmt"].values
        probs = self.test_xgb_probs
        y = self.y_test

        base_mask = (raw_amt <= 50.0) if micro_only else np.ones(len(self.X_test), dtype=bool)
        high_idx = np.where(base_mask & (probs >= thresh))[0]
        med_idx = np.where(base_mask & (probs >= max(0.38, thresh * 0.55)) & (probs < thresh))[0]
        low_idx = np.where(base_mask & (probs < max(0.38, thresh * 0.55)))[0]

        rng = np.random.default_rng()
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
        if chosen_indices:
            # Slice actual scaled rows from X_test.parquet and run live model inference
            X_batch = self.X_test.iloc[chosen_indices]
            batch_xgb_probs = self.xgb_model.predict_proba(X_batch)[:, 1]
            batch_ifo_pcts = _iforest_df_to_pct(self.iforest_model.decision_function(X_batch))

            # Inverse-transform sampled features directly from scaler and encoder
            inv_df = X_batch.copy()
            inv_df[self.num_cols] = self.scaler.inverse_transform(X_batch[self.num_cols])
            inv_df[self.cat_cols] = self.encoder.inverse_transform(X_batch[self.cat_cols])

            for pos, idx in enumerate(chosen_indices):
                idx_int = int(idx)
                rec = self._row_to_transaction(
                    idx=idx_int,
                    row=inv_df.iloc[pos],
                    xgb_prob=float(batch_xgb_probs[pos]),
                    iforest_pct=float(batch_ifo_pcts[pos]),
                    truth=int(y[idx_int]),
                    threshold=thresh,
                )
                records.append(rec)

        return records

    def score_simulated_transaction(self, req: SimulateTransactionRequest) -> TransactionRecord:
        self._ensure_ready()
        thresh = float(req.threshold if req.threshold is not None else self.active_threshold)
        now = datetime.now(timezone.utc)

        amt = float(req.amount)
        card_mean = max(0.5, float(req.card_mean_amt))
        card_std = max(1.0, card_mean * 0.45)
        ratio = amt / (card_mean + 1.0)
        zscore = (amt - card_mean) / (card_std + 1.0)
        is_night = 1 if req.hour in (0, 1, 2, 3, 4, 5) else 0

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
            masked_phone=f"{card_acct} (Alert Line)",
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
