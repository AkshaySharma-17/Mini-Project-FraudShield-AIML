import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException

from backend import main as api_main
from backend.engine import FraudShieldEngine
from backend.schemas import (
    FreezeAccountRequest,
    SimulateTransactionRequest,
    UnfreezeAccountRequest,
)


class TestFraudShieldBackend(unittest.TestCase):
    def test_status_loads_real_models_and_dataset(self):
        data = api_main.get_status()
        self.assertTrue(data.model_loaded)
        self.assertTrue(data.dataset_loaded)
        self.assertEqual(data.mode, "real")
        self.assertEqual(data.test_dataset_rows, 118108)
        self.assertIsNone(data.error)

    def test_evaluate_returns_metrics_and_confusion_matrix(self):
        data = api_main.evaluate_model(threshold=0.8135)
        self.assertGreater(data.pr_auc, 0.5)
        cm = data.confusion_matrix
        self.assertEqual(cm.tn + cm.fp + cm.fn + cm.tp, 118108)

    def test_sample_transactions_uses_real_dataset_rows_and_live_inference(self):
        rows = api_main.sample_transactions(limit=12, risk_filter="all", micro_only=True, threshold=0.8135)
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(r.source == "test_dataset" for r in rows))
        self.assertTrue(all(r.transaction_id.startswith("ROW-") for r in rows))
        self.assertTrue(all(r.amount <= 50.0 for r in rows))
        self.assertGreaterEqual(len(rows[0].reason_codes), 1)

        # Sampling again draws live rows from X_test.parquet
        rows2 = api_main.sample_transactions(limit=12, risk_filter="all", micro_only=True, threshold=0.8135)
        self.assertEqual(len(rows2), 12)
        self.assertNotEqual([r.transaction_id for r in rows], [r.transaction_id for r in rows2])

    def test_missing_artifacts_raise_clear_error_without_fallback_rows(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            broken_engine = FraudShieldEngine(base_dir=Path(tmpdir))
            st = broken_engine.get_status()
            self.assertFalse(st.model_loaded)
            self.assertFalse(st.dataset_loaded)
            self.assertIsNotNone(st.error)
            self.assertIn("Missing required model or dataset artifact(s)", st.error)

            with self.assertRaises(RuntimeError) as ctx:
                broken_engine.sample_transactions(limit=10)
            self.assertIn("Missing required model or dataset artifact(s)", str(ctx.exception))

            orig_engine = api_main.engine
            api_main.engine = broken_engine
            try:
                with self.assertRaises(HTTPException) as http_exc:
                    api_main.sample_transactions(limit=10)
                self.assertEqual(http_exc.exception.status_code, 503)
                self.assertIn("Missing required model or dataset artifact(s)", http_exc.exception.detail)
            finally:
                api_main.engine = orig_engine

    def test_four_plus_wrong_pin_rule_triggers_high_risk(self):
        tx = api_main.score_transaction(
            SimulateTransactionRequest(
                amount=5.25,
                card_mean_amt=6.0,
                hour=14,
                day_of_week=2,
                time_since_last_txn_sec=3600,
                txns_last_1hr=0,
                txns_last_24hr=1,
                failed_pin_attempts=5,
                channel="W",
                card_network="visa",
                card_type="debit",
                device_type="mobile",
                card_account_id="CRD-TEST-PIN",
            )
        )
        self.assertEqual(tx.risk_level, "HIGH")
        self.assertGreaterEqual(tx.final_risk_score, 90)
        codes = [r.code for r in tx.reason_codes]
        self.assertIn("PIN_BREACH_GT_4", codes)

    def test_freeze_and_unfreeze_lifecycle(self):
        freeze_entry = api_main.freeze_account(
            FreezeAccountRequest(
                card_account_id="CRD-TEST-LOCK",
                transaction_id="TXN-LOCK-1",
                reason="Test lock",
                risk_score=95,
            )
        )
        self.assertEqual(freeze_entry.event_type, "ACCOUNT_FROZEN")

        st = api_main.get_status()
        self.assertIn("CRD-TEST-LOCK", st.frozen_accounts)

        unfreeze_entry = api_main.unfreeze_account(
            UnfreezeAccountRequest(card_account_id="CRD-TEST-LOCK")
        )
        self.assertEqual(unfreeze_entry.event_type, "ACCOUNT_UNFROZEN")


if __name__ == "__main__":
    unittest.main()
