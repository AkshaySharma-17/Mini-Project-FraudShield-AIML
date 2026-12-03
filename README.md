# Fraud Shield – Real-Time Anomaly Detection for Digital Micro-Transactions

**Academic Mini Project | B.Tech CSE (AI & ML), GLA University, Mathura (2026–27)**  
**Team ID:** 46

## Team Members & Roles
- **Akshay Sharma** – Team Leader
- **Ankit Chaudhary** – Team Member
- **Girraj Soni** – Team Member

---

## Project Overview
**Fraud Shield** is an academic machine-learning prototype designed to detect suspicious digital micro-transactions, assign a risk score, map predictions to actionable risk levels (**Low**, **Medium**, **High**), and demonstrate simulated security responses through an interactive Streamlit dashboard.

> **Scope Note:** This prototype uses public or simulated transaction datasets for academic demonstration. It does not process real banking credentials, access private banking systems, or execute real financial transactions.

---

## Problem Statement & Key Challenges
High-volume digital payments and small-value online transactions can mask fraudulent activity, while static rules often struggle with evolving patterns and generate unnecessary false positives. Additionally, fraud datasets are heavily imbalanced, meaning overall accuracy alone is insufficient.

Key challenges addressed in the project include:
- Highly imbalanced transaction classes
- Evolving fraud patterns over time
- Distinguishing benign anomalies from actual fraud
- Minimizing false positives that inconvenience legitimate users
- Evaluating performance beyond a single metric while keeping outputs interpretable

---

## Proposed Methodology & Architecture
Fraud Shield combines unsupervised anomaly detection with supervised classification so that anomaly signals and labelled fraud patterns complement each other:

```text
Transaction Dataset
  -> Preprocessing
  -> Feature Engineering
  -> SMOTE (on training split only)
  -> Isolation Forest + XGBoost
  -> Risk Engine (Risk Score -> Low / Medium / High Risk + Suggested Action)
  -> Streamlit Dashboard
```

### Core Components & Workflow
- **Data Preprocessing & Feature Engineering:** Handles missing values, duplicates, encoding, scaling, and train/test splitting before oversampling to prevent data leakage, constructing features such as transaction amount, type, frequency, short-window activity, timing, and behavioural deviations.
- **SMOTE:** Balances the minority fraud class strictly within the training set after the train/test split.
- **Isolation Forest:** Unsupervised anomaly detection that scores isolated/unusual observations.
- **XGBoost:** Supervised gradient-boosted tree classifier for structured/tabular transaction features.
- **Risk Classification & Response Simulation:** Maps model signals to:
  - **Low Risk:** Allow transaction
  - **Medium Risk:** Request additional verification
  - **High Risk:** Flag transaction and demonstrate MFA/security response

---

## Tech Stack
- **Language:** Python
- **Data Processing:** Pandas, NumPy
- **Machine Learning & Imbalance Handling:** Scikit-learn, XGBoost, Imbalanced-learn (SMOTE)
- **Visualization & Dashboard:** Matplotlib, Seaborn, Streamlit
- **Tools & Version Control:** VS Code, Jupyter Notebook, Git, GitHub

---

## Evaluation & Implementation Roadmap
- **Evaluation Metrics:** Precision, Recall, F1-score, PR-AUC, and Confusion Matrix (TP, TN, FP, FN), alongside data, model, application, and performance tests.
- **Phases:**
  1. Dataset collection, inspection, and preprocessing
  2. Feature engineering and exploratory analysis
  3. SMOTE and baseline model experiments
  4. Isolation Forest and XGBoost development
  5. Evaluation, threshold/risk tuning, and model selection
  6. Streamlit dashboard and integration
  7. Testing, documentation, and final presentation

---

## Future Scope
Potential extensions beyond the local Streamlit prototype include a FastAPI prediction service, Docker containerization, cloud deployment, streaming ingestion (e.g., Kafka), SHAP-based explainability, graph-based fraud detection, and automated model monitoring/retraining.