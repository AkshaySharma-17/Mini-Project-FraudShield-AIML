import {
  AuditLogEntry,
  EngineMode,
  EvaluationMetricsResponse,
  SimulateTransactionRequest,
  SystemStatusResponse,
  TransactionRecord,
} from "./types";

const API_BASE = "/api";

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${url}`, {
    headers: init?.body instanceof FormData ? undefined : { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    let message = text || `HTTP ${res.status}`;
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      if (parsed?.detail) message = parsed.detail;
    } catch {
      // Keep raw text when response is not JSON
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getStatus: () => apiFetch<SystemStatusResponse>("/status"),
  switchMode: (mode: EngineMode) =>
    apiFetch<SystemStatusResponse>("/mode", {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),
  evaluate: (threshold?: number) => {
    const qs = threshold !== undefined ? `?threshold=${threshold.toFixed(4)}` : "";
    return apiFetch<EvaluationMetricsResponse>(`/evaluate${qs}`);
  },
  sampleTransactions: (params: {
    limit?: number;
    risk_filter?: string;
    micro_only?: boolean;
    threshold?: number;
  }) => {
    const q = new URLSearchParams();
    if (params.limit) q.set("limit", String(params.limit));
    if (params.risk_filter) q.set("risk_filter", params.risk_filter);
    if (params.micro_only !== undefined) q.set("micro_only", String(params.micro_only));
    if (params.threshold !== undefined) q.set("threshold", params.threshold.toFixed(4));
    return apiFetch<TransactionRecord[]>(`/transactions/sample?${q.toString()}`);
  },
  scoreTransaction: (payload: SimulateTransactionRequest) =>
    apiFetch<TransactionRecord>("/score", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  freezeAccount: (payload: {
    card_account_id: string;
    transaction_id?: string;
    reason: string;
    risk_score?: number;
    triggered_by?: string;
  }) =>
    apiFetch<AuditLogEntry>("/accounts/freeze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  unfreezeAccount: (payload: { card_account_id: string; verified_by?: string }) =>
    apiFetch<AuditLogEntry>("/accounts/unfreeze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  completeCall: (payload: {
    card_account_id: string;
    transaction_id?: string;
    reason: string;
    risk_score?: number;
  }) =>
    apiFetch<AuditLogEntry>("/calls/complete", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getAuditLog: () => apiFetch<AuditLogEntry[]>("/audit-log"),
  uploadArtifacts: (files: File[]) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return apiFetch<SystemStatusResponse>("/artifacts/upload", {
      method: "POST",
      body: form,
    });
  },
  resetArtifacts: () =>
    apiFetch<SystemStatusResponse>("/artifacts/reset", {
      method: "POST",
    }),
};
