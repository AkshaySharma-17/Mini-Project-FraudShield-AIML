import os
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (
    average_precision_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import OrdinalEncoder, StandardScaler
from xgboost import XGBClassifier

os.makedirs("data/processed", exist_ok=True)
os.makedirs("models", exist_ok=True)

tx = pd.read_csv("data/train_transaction.csv")
identity = pd.read_csv("data/train_identity.csv")

df = tx.merge(identity, on="TransactionID", how="left")
df = df.drop_duplicates(subset=["TransactionID"]).sort_values("TransactionDT").reset_index(drop=True)

df["hour"] = ((df["TransactionDT"] // 3600) % 24).astype(int)
df["day_of_week"] = ((df["TransactionDT"] // 86400) % 7).astype(int)
df["log_amt"] = np.log1p(df["TransactionAmt"])
df["is_night"] = df["hour"].isin([0, 1, 2, 3, 4, 5]).astype(int)

card_key = (
    df["card1"].fillna(-1).astype(str)
    + "_"
    + df["card4"].fillna("MISSING").astype(str)
    + "_"
    + df["addr1"].fillna(-1).astype(str)
)
df["card_key"] = card_key

card_stats = df.groupby("card_key")["TransactionAmt"].agg(["mean", "std", "count"]).reset_index()
card_stats.columns = ["card_key", "card_mean_amt", "card_std_amt", "card_txn_count"]
df = df.merge(card_stats, on="card_key", how="left")

df["amt_to_mean_ratio"] = df["TransactionAmt"] / (df["card_mean_amt"] + 1.0)
df["amt_zscore"] = (df["TransactionAmt"] - df["card_mean_amt"]) / (df["card_std_amt"].fillna(0.0) + 1.0)

df = df.sort_values(["card_key", "TransactionDT"]).reset_index(drop=True)
df["prev_dt"] = df.groupby("card_key")["TransactionDT"].shift(1)
df["time_since_last_txn_sec"] = (df["TransactionDT"] - df["prev_dt"]).fillna(999999)
df["txns_last_1hr"] = (df["time_since_last_txn_sec"] <= 3600).astype(int)
df["txns_last_24hr"] = (df["time_since_last_txn_sec"] <= 86400).astype(int)

num_cols = [
    "TransactionAmt",
    "log_amt",
    "hour",
    "day_of_week",
    "is_night",
    "addr1",
    "card1",
    "card2",
    "card3",
    "card5",
    "card_mean_amt",
    "card_std_amt",
    "card_txn_count",
    "amt_to_mean_ratio",
    "amt_zscore",
    "time_since_last_txn_sec",
    "txns_last_1hr",
    "txns_last_24hr",
    "C1",
    "C2",
    "C13",
    "C14",
    "D1",
]

cat_cols = [
    "ProductCD",
    "card4",
    "card6",
    "P_emaildomain",
    "R_emaildomain",
    "DeviceType",
    "DeviceInfo",
]

num_cols = [c for c in num_cols if c in df.columns]
cat_cols = [c for c in cat_cols if c in df.columns]

X = df[num_cols + cat_cols].copy()
y = df["isFraud"].astype(int)

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, stratify=y, random_state=42
)

for col in num_cols:
    median_val = X_train[col].median()
    X_train[col] = X_train[col].fillna(median_val)
    X_test[col] = X_test[col].fillna(median_val)

for col in cat_cols:
    X_train[col] = X_train[col].fillna("MISSING").astype(str)
    X_test[col] = X_test[col].fillna("MISSING").astype(str)

encoder = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)
X_train[cat_cols] = encoder.fit_transform(X_train[cat_cols])
X_test[cat_cols] = encoder.transform(X_test[cat_cols])

scaler = StandardScaler()
X_train[num_cols] = scaler.fit_transform(X_train[num_cols])
X_test[num_cols] = scaler.transform(X_test[num_cols])

contamination = float(y_train.mean())
iforest = IsolationForest(
    n_estimators=200,
    contamination=contamination,
    random_state=42,
    n_jobs=-1,
)
iforest.fit(X_train)

neg_count = int((y_train == 0).sum())
pos_count = int((y_train == 1).sum())
scale_pos_weight = neg_count / max(pos_count, 1)

xgb = XGBClassifier(
    n_estimators=350,
    max_depth=7,
    learning_rate=0.06,
    subsample=0.85,
    colsample_bytree=0.85,
    min_child_weight=3,
    scale_pos_weight=scale_pos_weight,
    eval_metric="aucpr",
    random_state=42,
    n_jobs=-1,
)
xgb.fit(X_train, y_train)

y_prob = xgb.predict_proba(X_test)[:, 1]

precisions, recalls, thresholds = precision_recall_curve(y_test, y_prob)
f1_scores = (2 * precisions[:-1] * recalls[:-1]) / (precisions[:-1] + recalls[:-1] + 1e-8)
best_idx = int(np.argmax(f1_scores))
best_thresh = float(thresholds[best_idx])

y_pred_best = (y_prob >= best_thresh).astype(int)

print("PR-AUC:", round(average_precision_score(y_test, y_prob), 4))
print(f"Best Threshold: {best_thresh:.4f}")
print("Precision:", round(precision_score(y_test, y_pred_best), 4))
print("Recall:", round(recall_score(y_test, y_pred_best), 4))
print("F1-Score:", round(f1_score(y_test, y_pred_best), 4))
print("\nConfusion Matrix:\n", confusion_matrix(y_test, y_pred_best))
print("\nClassification Report:\n", classification_report(y_test, y_pred_best, digits=4))

joblib.dump(xgb, "models/xgb_model.joblib")
joblib.dump(iforest, "models/iforest_model.joblib")
joblib.dump(scaler, "models/scaler.joblib")
joblib.dump(encoder, "models/encoder.joblib")
joblib.dump(num_cols + cat_cols, "models/feature_names.joblib")
joblib.dump(best_thresh, "models/best_threshold.joblib")

X_test.to_parquet("data/processed/X_test.parquet", index=False)
y_test.to_frame("isFraud").to_parquet("data/processed/y_test.parquet", index=False)