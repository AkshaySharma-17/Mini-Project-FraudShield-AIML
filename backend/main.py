from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .engine import FraudShieldEngine
from .schemas import (
    AuditLogEntry,
    EvaluationMetricsResponse,
    FreezeAccountRequest,
    ModeSwitchRequest,
    SimulateTransactionRequest,
    SystemStatusResponse,
    TransactionRecord,
    UnfreezeAccountRequest,
)


ALLOWED_ARTIFACT_NAMES = {
    "xgb_model.joblib",
    "iforest_model.joblib",
    "scaler.joblib",
    "encoder.joblib",
    "feature_names.joblib",
    "best_threshold.joblib",
    "X_test.parquet",
    "y_test.parquet",
}

app = FastAPI(
    title="Fraud Shield API",
    description="Real-Time Micro-Transaction Risk & Automated Response Prototype (XGBoost + Isolation Forest)",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

engine = FraudShieldEngine()


@app.get("/api/status", response_model=SystemStatusResponse)
def get_status():
    return engine.get_status()


@app.post("/api/mode", response_model=SystemStatusResponse)
def switch_mode(req: ModeSwitchRequest):
    try:
        engine.set_mode(req.mode)
        return engine.get_status()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.get("/api/evaluate", response_model=EvaluationMetricsResponse)
def evaluate_model(threshold: Optional[float] = Query(None, ge=0.01, le=0.99)):
    try:
        return engine.evaluate(threshold=threshold)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.get("/api/transactions/sample", response_model=List[TransactionRecord])
def sample_transactions(
    limit: int = Query(24, ge=4, le=100),
    risk_filter: str = Query("all"),
    micro_only: bool = Query(False),
    threshold: Optional[float] = Query(None, ge=0.01, le=0.99),
):
    try:
        return engine.sample_transactions(
            limit=limit,
            risk_filter=risk_filter,
            micro_only=micro_only,
            threshold=threshold,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.post("/api/score", response_model=TransactionRecord)
def score_transaction(req: SimulateTransactionRequest):
    try:
        return engine.score_simulated_transaction(req)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.post("/api/accounts/freeze", response_model=AuditLogEntry)
def freeze_account(req: FreezeAccountRequest):
    return engine.freeze_account(
        card_account_id=req.card_account_id,
        transaction_id=req.transaction_id,
        reason=req.reason,
        risk_score=req.risk_score,
        triggered_by=req.triggered_by,
    )


@app.post("/api/accounts/unfreeze", response_model=AuditLogEntry)
def unfreeze_account(req: UnfreezeAccountRequest):
    return engine.unfreeze_account(
        card_account_id=req.card_account_id,
        verified_by=req.verified_by,
    )


@app.post("/api/calls/complete", response_model=AuditLogEntry)
def complete_call(req: FreezeAccountRequest):
    return engine.log_call_completed(
        card_account_id=req.card_account_id,
        transaction_id=req.transaction_id,
        risk_score=req.risk_score,
    )


@app.get("/api/audit-log", response_model=List[AuditLogEntry])
def get_audit_log():
    return engine.audit_log


@app.post("/api/artifacts/upload", response_model=SystemStatusResponse)
async def upload_artifacts(files: List[UploadFile] = File(...)):
    saved = []
    for f in files:
        fname = Path(f.filename or "").name
        if fname not in ALLOWED_ARTIFACT_NAMES:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported artifact filename '{fname}'. Expected one of: {sorted(ALLOWED_ARTIFACT_NAMES)}",
            )
        dest = engine.uploaded_dir / fname
        content = await f.read()
        dest.write_bytes(content)
        saved.append(fname)

    if not saved:
        raise HTTPException(status_code=400, detail="No valid artifact files provided.")

    engine.reload_artifacts()
    return engine.get_status()


@app.post("/api/artifacts/reset", response_model=SystemStatusResponse)
def reset_artifacts():
    for p in engine.uploaded_dir.glob("*"):
        if p.is_file():
            p.unlink()
    engine.reload_artifacts()
    return engine.get_status()


# Serve built frontend bundle if present
_dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _dist_dir.exists():
    app.mount("/", StaticFiles(directory=str(_dist_dir), html=True), name="frontend")
