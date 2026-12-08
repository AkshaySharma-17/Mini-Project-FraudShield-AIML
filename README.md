# Fraud Shield — Real-Time Micro-Transaction Risk & Automated Response Console

An academic ML prototype for real-time anomaly detection on digital micro-transactions using a hybrid **XGBoost** (supervised fraud classifier) + **Isolation Forest** (unsupervised anomaly detector) pipeline, built with **FastAPI**, **React**, **TypeScript**, and **Tailwind CSS**.

> **Disclaimer:** Academic ML prototype using public IEEE-CIS / simulated transaction data. No real banking credentials or real financial execution are used.

## Features

- **Real Hybrid Model & Fallback Mode:** Automatically loads `models/` (`xgb_model.joblib`, `iforest_model.joblib`, `scaler.joblib`, `encoder.joblib`, `feature_names.joblib`, `best_threshold.joblib`) and `data/processed/` (`X_test.parquet`, `y_test.parquet`), with UI upload support and a clean mock/fallback preview mode.
- **Real-Time Transaction Feed & Simulator:** Stream sampled test transactions and simulate custom micro-transactions with behavioral, amount deviation, timing, and velocity controls.
- **4+ Consecutive Wrong PIN Rule:** Setting Failed PIN Attempts `> 4` automatically flags the transaction as suspicious, adds the `PIN_BREACH_GT_4` reason code, elevates Risk Level to `HIGH`, and initiates the Automated AI Fraud Call & Account Freeze flow.
- **Automated AI Fraud Call & Instant Account Freeze Modal:** Simulates outbound security dialing (`Dialing -> Connected -> AI Voice Alert -> Account Frozen -> Call Completed`), speaks the alert via Web Speech API (`speechSynthesis`) with live synchronized transcript and mute toggle, places the account into `FROZEN (Security Lock)` status, logs events in the Audit Timeline, and supports `Unfreeze Account (Demo Reset)`.
- **Model Evaluation & Thresholds:** Interactive threshold slider across the 118,108 test rows displaying PR-AUC, Precision, Recall, F1-Score, Confusion Matrix, and Precision/Recall/F1 curves.

## Running Locally

### Option 1: Single-Server Production Build (Backend serves API + built Frontend)
```powershell
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
Then open `http://127.0.0.1:8000`.

### Option 2: Development Mode (Hot-reload Frontend + Backend)
Terminal 1 (Backend API):
```powershell
uvicorn backend.main:app --reload --port 8000
```
Terminal 2 (Frontend Vite dev server):
```powershell
cd frontend
npm run dev
```
Then open `http://localhost:5173`.
