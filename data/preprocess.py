import os
import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import OrdinalEncoder, StandardScaler

os.makedirs("data/processed", exist_ok=True)
os.makedirs("models", exist_ok=True)

tx = pd.read_csv("data/train_transaction.csv")
identity = pd.read_csv("data/train_identity.csv")

df = tx.merge(identity, on="TransactionID", how="left")
df = df.drop_duplicates(subset=["TransactionID"]).reset_index(drop=True)

df["hour"] = ((df["TransactionDT"] // 3600) % 24).astype(int)
df["day_of_week"] = ((df["TransactionDT"] // 86400) % 7).astype(int)
df["log_amt"] = np.log1p(df["TransactionAmt"])

card_key = df["card1"].astype(str) + "_" + df["addr1"].fillna(-1).astype(str)
df["card_key"] = card_key

card_stats = df.groupby("card_key")["TransactionAmt"].agg(["mean", "std", "count"]).reset_index()
card_stats.columns = ["card_key", "card_mean_amt", "card_std_amt", "card_txn_count"]
df = df.merge(card_stats, on="card_key", how="left")

df["amt_to_mean_ratio"] = df["TransactionAmt"] / (df["card_mean_amt"] + 1.0)
df["amt_zscore"] = (df["TransactionAmt"] - df["card_mean_amt"]) / (df["card_std_amt"].fillna(0.0) + 1.0)

df = df.sort_values(["card_key", "TransactionDT"]).reset_index(drop=True)
df["prev_dt"] = df.groupby("card_key")["TransactionDT"].shift(1)
df["time_since_last_txn_sec"] = (df["TransactionDT"] - df["prev_dt"]).fillna(999999)

num_cols = [
    "TransactionAmt",
    "log_amt",
    "hour",
    "day_of_week",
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

X_train.to_parquet("data/processed/X_train.parquet", index=False)
X_test.to_parquet("data/processed/X_test.parquet", index=False)
y_train.to_frame("isFraud").to_parquet("data/processed/y_train.parquet", index=False)
y_test.to_frame("isFraud").to_parquet("data/processed/y_test.parquet", index=False)

joblib.dump(scaler, "models/scaler.joblib")
joblib.dump(encoder, "models/encoder.joblib")
joblib.dump(num_cols + cat_cols, "models/feature_names.joblib")

print("Preprocessing complete.")
print("X_train shape:", X_train.shape)
print("X_test shape:", X_test.shape)