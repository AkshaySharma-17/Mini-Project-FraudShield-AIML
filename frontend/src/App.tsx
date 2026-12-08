import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { AuditTimeline } from "./components/AuditTimeline";
import { EvaluationView } from "./components/EvaluationView";
import { FraudCallModal } from "./components/FraudCallModal";
import { ActiveTab, HeaderBar } from "./components/HeaderBar";
import { TransactionFeed } from "./components/TransactionFeed";
import { TransactionSimulator } from "./components/TransactionSimulator";
import {
  AuditLogEntry,
  EvaluationMetricsResponse,
  SimulateTransactionRequest,
  SystemStatusResponse,
  TransactionRecord,
} from "./types";

export function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("operations");
  const [status, setStatus] = useState<SystemStatusResponse | null>(null);
  const [metrics, setMetrics] = useState<EvaluationMetricsResponse | null>(null);
  const [threshold, setThreshold] = useState<number>(0);

  const [transactions, setTransactions] = useState<TransactionRecord[]>([]);
  const [riskFilter, setRiskFilter] = useState<string>("all");
  const [microOnly, setMicroOnly] = useState<boolean>(true);
  const [feedLoading, setFeedLoading] = useState<boolean>(false);
  const [simSubmitting, setSimSubmitting] = useState<boolean>(false);
  const [evalLoading, setEvalLoading] = useState<boolean>(false);

  const [auditLog, setAuditLog] = useState<AuditLogEntry[]>([]);
  const [modalTransaction, setModalTransaction] = useState<TransactionRecord | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const fetchFeed = useCallback(
    async (filterVal: string, microVal: boolean, threshVal: number) => {
      setFeedLoading(true);
      try {
        const list = await api.sampleTransactions({
          limit: 20,
          risk_filter: filterVal,
          micro_only: microVal,
          threshold: threshVal,
        });
        setTransactions(list);
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : "Failed to load transaction stream.");
      } finally {
        setFeedLoading(false);
      }
    },
    []
  );

  const fetchStatusAndAudit = useCallback(async () => {
    const [st, logs] = await Promise.all([api.getStatus(), api.getAuditLog()]);
    setStatus(st);
    setAuditLog(logs);
    return st;
  }, []);

  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        const st = await fetchStatusAndAudit();
        if (!mounted) return;
        if (st.error) {
          setErrorBanner(st.error);
          return;
        }
        const initThresh = st.active_threshold;
        setThreshold(initThresh);
        const [ev] = await Promise.all([
          api.evaluate(initThresh),
          fetchFeed("all", true, initThresh),
        ]);
        if (mounted) setMetrics(ev);
      } catch (err) {
        if (mounted) {
          setErrorBanner(
            err instanceof Error
              ? `Backend connection error: ${err.message}`
              : "Failed to initialize Fraud Shield backend."
          );
        }
      }
    })();
    return () => {
      mounted = false;
    };
  }, [fetchFeed, fetchStatusAndAudit]);

  const handleFilterChange = (newFilter: string) => {
    setRiskFilter(newFilter);
    fetchFeed(newFilter, microOnly, threshold);
  };

  const handleMicroOnlyChange = (val: boolean) => {
    setMicroOnly(val);
    fetchFeed(riskFilter, val, threshold);
  };

  const handleThresholdChange = async (newThreshold: number) => {
    setThreshold(newThreshold);
    setEvalLoading(true);
    try {
      const ev = await api.evaluate(newThreshold);
      setMetrics(ev);
      await fetchFeed(riskFilter, microOnly, newThreshold);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed updating threshold.");
    } finally {
      setEvalLoading(false);
    }
  };

  const handleSimulate = async (payload: SimulateTransactionRequest) => {
    setSimSubmitting(true);
    setErrorBanner(null);
    try {
      const scored = await api.scoreTransaction(payload);
      setTransactions((prev) => [scored, ...prev.slice(0, 29)]);
      const logs = await api.getAuditLog();
      setAuditLog(logs);

      if (scored.risk_level === "HIGH") {
        setModalTransaction(scored);
      }
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Simulation scoring failed.");
    } finally {
      setSimSubmitting(false);
    }
  };

  const handleFreezeAccount = async (tx: TransactionRecord, reason: string) => {
    try {
      await api.freezeAccount({
        card_account_id: tx.card_account_id,
        transaction_id: tx.transaction_id,
        reason,
        risk_score: tx.final_risk_score,
        triggered_by:
          tx.failed_pin_attempts > 4
            ? "PIN > 4 Guard & AI Voice Alert"
            : "Automated AI Fraud Response",
      });
      setTransactions((prev) =>
        prev.map((item) =>
          item.card_account_id === tx.card_account_id
            ? { ...item, account_status: "FROZEN" }
            : item
        )
      );
      await fetchStatusAndAudit();
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to freeze account.");
    }
  };

  const handleUnfreezeAccount = async (cardAccountId: string) => {
    try {
      await api.unfreezeAccount({
        card_account_id: cardAccountId,
        verified_by: "Operator Demo Reset / Identity Verified",
      });
      setTransactions((prev) =>
        prev.map((item) =>
          item.card_account_id === cardAccountId
            ? { ...item, account_status: "ACTIVE" }
            : item
        )
      );
      await fetchStatusAndAudit();
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to unfreeze account.");
    }
  };

  const handleCallCompleted = async (tx: TransactionRecord) => {
    try {
      await api.completeCall({
        card_account_id: tx.card_account_id,
        transaction_id: tx.transaction_id,
        reason: "AI voice security alert delivered",
        risk_score: tx.final_risk_score,
      });
      const logs = await api.getAuditLog();
      setAuditLog(logs);
    } catch {
      // Non-blocking audit log update
    }
  };

  const frozenAccounts = status?.frozen_accounts ?? [];
  const highRiskCount = transactions.filter((t) => t.risk_level === "HIGH").length;
  const medRiskCount = transactions.filter((t) => t.risk_level === "MEDIUM").length;

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <HeaderBar
        activeTab={activeTab}
        onTabChange={setActiveTab}
        frozenCount={frozenAccounts.length}
      />

      <main className="mx-auto max-w-[1440px] px-4 py-5 sm:px-6">
        {errorBanner && (
          <div className="mb-4 flex items-center justify-between rounded-md border border-red-200 bg-[#FEE2E2] px-4 py-2.5 text-xs font-medium text-[#B91C1C]">
            <span>{errorBanner}</span>
            <button
              type="button"
              onClick={() => setErrorBanner(null)}
              className="font-bold underline"
            >
              Dismiss
            </button>
          </div>
        )}

        {activeTab === "operations" && (
          <div className="space-y-5">
            {/* Compact KPI Strip */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-lg border border-[#E2E8F0] bg-white px-4 py-3 shadow-sm">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                  Active Stream Window
                </div>
                <div className="mt-1 flex items-baseline justify-between">
                  <span className="font-mono text-xl font-bold text-[#0F172A] tabular-nums">
                    {transactions.length} txns
                  </span>
                  <span className="text-[11px] text-[#475569] tabular-nums">
                    {status ? `${status.test_dataset_rows.toLocaleString()} test pool` : "Loading"}
                  </span>
                </div>
              </div>

              <div className="rounded-lg border border-[#E2E8F0] bg-white px-4 py-3 shadow-sm">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                  High / Medium Alerts
                </div>
                <div className="mt-1 flex items-baseline gap-2.5">
                  <span className="font-mono text-xl font-bold text-[#B91C1C] tabular-nums">
                    {highRiskCount} HIGH
                  </span>
                  <span className="font-mono text-sm font-semibold text-[#C2410C] tabular-nums">
                    {medRiskCount} MED
                  </span>
                </div>
              </div>

              <div className="rounded-lg border border-[#E2E8F0] bg-white px-4 py-3 shadow-sm">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                  Security Account Locks
                </div>
                <div className="mt-1 flex items-baseline justify-between">
                  <span
                    className={`font-mono text-xl font-bold tabular-nums ${
                      frozenAccounts.length > 0 ? "text-[#B91C1C]" : "text-emerald-700"
                    }`}
                  >
                    {frozenAccounts.length} FROZEN
                  </span>
                  <span className="text-[11px] text-[#475569]">Instant Lock Ready</span>
                </div>
              </div>
            </div>

            {/* Main 12-Col Grid: Simulator Left + Feed/Audit Right */}
            <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
              <div className="xl:col-span-4">
                <TransactionSimulator
                  activeThreshold={threshold}
                  isSubmitting={simSubmitting}
                  onSimulate={handleSimulate}
                />
              </div>

              <div className="space-y-5 xl:col-span-8">
                <TransactionFeed
                  transactions={transactions}
                  riskFilter={riskFilter}
                  microOnly={microOnly}
                  isLoading={feedLoading}
                  onFilterChange={handleFilterChange}
                  onMicroOnlyChange={handleMicroOnlyChange}
                  onRefresh={() => fetchFeed(riskFilter, microOnly, threshold)}
                  onTriggerFraudCall={(tx) => setModalTransaction(tx)}
                  onUnfreezeAccount={handleUnfreezeAccount}
                />

                <AuditTimeline
                  entries={auditLog}
                  frozenAccounts={frozenAccounts}
                  onUnfreezeAccount={handleUnfreezeAccount}
                />
              </div>
            </div>
          </div>
        )}

        {activeTab === "evaluation" && (
          <EvaluationView
            metrics={metrics}
            threshold={threshold}
            isLoading={evalLoading}
            onThresholdChange={handleThresholdChange}
          />
        )}
      </main>

      <FraudCallModal
        transaction={modalTransaction}
        isFrozen={
          modalTransaction ? frozenAccounts.includes(modalTransaction.card_account_id) : false
        }
        onClose={() => setModalTransaction(null)}
        onFreezeAccount={handleFreezeAccount}
        onUnfreezeAccount={handleUnfreezeAccount}
        onCallCompleted={handleCallCompleted}
      />
    </div>
  );
}

export default App;
