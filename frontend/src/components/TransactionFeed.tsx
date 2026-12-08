import React, { useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Lock,
  PhoneCall,
  RefreshCw,
  ShieldAlert,
  Unlock,
} from "lucide-react";
import { RiskLevel, TransactionRecord } from "../types";

interface TransactionFeedProps {
  transactions: TransactionRecord[];
  riskFilter: string;
  microOnly: boolean;
  isLoading: boolean;
  onFilterChange: (filter: string) => void;
  onMicroOnlyChange: (val: boolean) => void;
  onRefresh: () => void;
  onTriggerFraudCall: (tx: TransactionRecord) => void;
  onUnfreezeAccount: (cardAccountId: string) => Promise<void>;
}

const riskBadgeClass = (level: RiskLevel): string => {
  if (level === "HIGH") {
    return "border-red-200 bg-[#FEE2E2] text-[#B91C1C]";
  }
  if (level === "MEDIUM") {
    return "border-orange-200 bg-[#FFEDD5] text-[#C2410C]";
  }
  return "border-emerald-200 bg-emerald-50 text-emerald-800";
};

const formatGap = (sec: number): string => {
  if (sec < 60) return `${Math.round(sec)}s gap`;
  if (sec < 3600) return `${Math.round(sec / 60)}m gap`;
  return `${(sec / 3600).toFixed(1)}h gap`;
};

export const TransactionFeed: React.FC<TransactionFeedProps> = ({
  transactions,
  riskFilter,
  microOnly,
  isLoading,
  onFilterChange,
  onMicroOnlyChange,
  onRefresh,
  onTriggerFraudCall,
  onUnfreezeAccount,
}) => {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const toggleExpand = (id: string) => {
    setExpandedId((prev) => (prev === id ? null : id));
  };

  return (
    <section className="rounded-lg border border-[#E2E8F0] bg-white shadow-sm">
      {/* Toolbar */}
      <div className="flex flex-col gap-3 border-b border-[#E2E8F0] px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-sm font-semibold text-[#0F172A]">
            Real-Time Micro-Transaction Risk Stream
          </h2>
          <p className="text-xs text-[#475569]">
            Click any transaction row to inspect behavioral reason codes and hybrid model contributions.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-0.5">
            {(["all", "high", "medium", "low"] as const).map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => onFilterChange(f)}
                className={`rounded px-2.5 py-1 text-xs font-semibold capitalize transition-colors ${
                  riskFilter === f
                    ? "bg-white text-[#0F172A] shadow-sm"
                    : "text-[#475569] hover:text-[#0F172A]"
                }`}
              >
                {f}
              </button>
            ))}
          </div>

          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#475569] hover:bg-[#F8FAFC]">
            <input
              type="checkbox"
              checked={microOnly}
              onChange={(e) => onMicroOnlyChange(e.target.checked)}
              className="rounded border-[#CBD5E1] text-[#0284C7] focus:ring-[#0284C7]"
            />
            Micro-Txns (&le; $50)
          </label>

          <button
            type="button"
            onClick={onRefresh}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#0F172A] transition-colors hover:bg-[#F8FAFC] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`} />
            Sample Feed
          </button>
        </div>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#475569]">
              <th className="py-2.5 pl-4 pr-2">Transaction</th>
              <th className="px-2.5 py-2.5 text-right">Amount</th>
              <th className="px-2.5 py-2.5">Card / Account</th>
              <th className="px-2.5 py-2.5">Channel</th>
              <th className="px-2.5 py-2.5">Velocity / PIN</th>
              <th className="px-2.5 py-2.5 text-center">Risk Score</th>
              <th className="px-2.5 py-2.5">Acct Status</th>
              <th className="py-2.5 pl-2.5 pr-4 text-right">Suggested Action &amp; Response</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {transactions.length === 0 ? (
              <tr>
                <td colSpan={8} className="px-4 py-8 text-center text-xs text-[#64748B]">
                  No transactions match the current filter. Try resetting the filter or simulating a transaction.
                </td>
              </tr>
            ) : (
              transactions.map((tx) => {
                const isExpanded = expandedId === tx.transaction_id;
                const isFrozen = tx.account_status === "FROZEN";

                return (
                  <React.Fragment key={tx.transaction_id}>
                    <tr
                      onClick={() => toggleExpand(tx.transaction_id)}
                      className={`cursor-pointer transition-colors hover:bg-[#F8FAFC] ${
                        tx.risk_level === "HIGH" ? "bg-red-50/25" : ""
                      }`}
                    >
                      <td className="py-2.5 pl-4 pr-2 whitespace-nowrap">
                        <div className="flex items-center gap-1.5">
                          {isExpanded ? (
                            <ChevronDown className="h-3.5 w-3.5 text-[#64748B]" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5 text-[#64748B]" />
                          )}
                          <div>
                            <div className="font-mono font-semibold text-[#0F172A]">
                              {tx.transaction_id}
                            </div>
                            <div className="text-[11px] text-[#64748B] tabular-nums">
                              {tx.timestamp}
                              {tx.source === "simulator" && (
                                <span className="ml-1.5 rounded bg-sky-50 px-1 py-0.2 text-[10px] font-semibold text-[#0284C7]">
                                  SIM
                                </span>
                              )}
                            </div>
                          </div>
                        </div>
                      </td>

                      <td className="px-2.5 py-2.5 text-right whitespace-nowrap">
                        <div className="font-semibold text-[#0F172A] tabular-nums">
                          ${tx.amount.toFixed(2)}
                        </div>
                        <div className="text-[11px] text-[#64748B] tabular-nums">
                          {tx.amt_to_mean_ratio.toFixed(1)}x avg
                        </div>
                      </td>

                      <td className="px-2.5 py-2.5 whitespace-nowrap">
                        <div className="font-mono font-medium text-[#0F172A]">
                          {tx.card_account_id}
                        </div>
                        <div className="text-[11px] text-[#64748B]">
                          {tx.card_network} • {tx.card_type}
                        </div>
                      </td>

                      <td className="px-2.5 py-2.5 whitespace-nowrap">
                        <div className="font-medium text-[#0F172A]">{tx.channel}</div>
                        <div className="text-[11px] text-[#64748B]">{tx.device_type}</div>
                      </td>

                      <td className="px-2.5 py-2.5 whitespace-nowrap">
                        <div className="text-[#0F172A] tabular-nums">
                          {formatGap(tx.time_since_last_txn_sec)} • {String(tx.hour).padStart(2, "0")}:00
                        </div>
                        <div className="mt-0.5 flex items-center gap-1.5">
                          <span className="text-[11px] text-[#64748B] tabular-nums">
                            {tx.txns_last_1hr}/hr
                          </span>
                          {tx.failed_pin_attempts > 0 && (
                            <span
                              className={`rounded px-1.5 py-0.2 text-[10px] font-bold tabular-nums ${
                                tx.failed_pin_attempts > 4
                                  ? "bg-[#B91C1C] text-white"
                                  : "bg-[#FFEDD5] text-[#C2410C]"
                              }`}
                            >
                              PIN fail: {tx.failed_pin_attempts}
                            </span>
                          )}
                        </div>
                      </td>

                      <td className="px-2.5 py-2.5 text-center whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <span className="font-mono text-sm font-bold text-[#0F172A] tabular-nums">
                            {tx.final_risk_score}
                          </span>
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${riskBadgeClass(
                              tx.risk_level
                            )}`}
                          >
                            {tx.risk_level}
                          </span>
                        </div>
                      </td>

                      <td className="px-2.5 py-2.5 whitespace-nowrap">
                        {isFrozen ? (
                          <span className="inline-flex items-center gap-1 rounded border border-red-300 bg-[#FEE2E2] px-2 py-0.5 text-[10px] font-bold text-[#B91C1C]">
                            <Lock className="h-3 w-3" />
                            FROZEN
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-800">
                            ACTIVE
                          </span>
                        )}
                      </td>

                      <td
                        className="py-2.5 pl-2.5 pr-4 text-right whitespace-nowrap"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="flex items-center justify-end gap-1.5">
                          {isFrozen ? (
                            <button
                              type="button"
                              onClick={() => onUnfreezeAccount(tx.card_account_id)}
                              className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#0F172A] hover:bg-[#F8FAFC]"
                            >
                              <Unlock className="h-3 w-3 text-[#0284C7]" />
                              Unfreeze (Reset)
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => onTriggerFraudCall(tx)}
                              className={`inline-flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                                tx.risk_level === "HIGH"
                                  ? "bg-[#B91C1C] text-white hover:bg-red-800"
                                  : "border border-[#E2E8F0] bg-white text-[#475569] hover:border-[#0284C7] hover:text-[#0284C7]"
                              }`}
                            >
                              <PhoneCall className="h-3 w-3" />
                              {tx.risk_level === "HIGH"
                                ? "Simulate Fraud Call & Freeze"
                                : "Demo Call & Freeze"}
                            </button>
                          )}
                        </div>
                        <div className="mt-0.5 text-[10px] text-[#64748B]">
                          {tx.suggested_action}
                        </div>
                      </td>
                    </tr>

                    {/* Expanded Explainability Reason Codes Row */}
                    {isExpanded && (
                      <tr className="bg-[#F8FAFC]">
                        <td colSpan={8} className="px-6 py-3">
                          <div className="flex flex-col gap-2.5 sm:flex-row sm:items-start sm:justify-between">
                            <div className="space-y-1.5">
                              <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-[#475569]">
                                <ShieldAlert className="h-3.5 w-3.5 text-[#0284C7]" />
                                Explainability Reason Codes ({tx.reason_codes.length})
                              </div>
                              <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                                {tx.reason_codes.map((rc) => (
                                  <div
                                    key={rc.code}
                                    className={`rounded-md border px-3 py-2 ${
                                      rc.severity === "critical"
                                        ? "border-red-200 bg-[#FEE2E2]/60"
                                        : rc.severity === "warning"
                                        ? "border-orange-200 bg-[#FFEDD5]/60"
                                        : "border-[#E2E8F0] bg-white"
                                    }`}
                                  >
                                    <div className="flex items-center justify-between gap-2">
                                      <span className="text-xs font-semibold text-[#0F172A]">
                                        {rc.label}
                                      </span>
                                      <span className="font-mono text-[10px] text-[#64748B]">
                                        {rc.code}
                                      </span>
                                    </div>
                                    <p className="mt-0.5 text-[11px] text-[#475569]">
                                      {rc.detail}
                                    </p>
                                  </div>
                                ))}
                              </div>
                            </div>

                            <div className="shrink-0 rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-[11px] text-[#475569] tabular-nums">
                              <div>
                                Historical Mean:{" "}
                                <strong className="text-[#0F172A]">
                                  ${tx.card_mean_amt.toFixed(2)}
                                </strong>
                              </div>
                              <div>
                                Registered Phone:{" "}
                                <strong className="font-mono text-[#0F172A]">
                                  {tx.masked_phone}
                                </strong>
                              </div>
                              {tx.ground_truth_fraud !== null && (
                                <div>
                                  Test Dataset Label:{" "}
                                  <strong
                                    className={
                                      tx.ground_truth_fraud === 1
                                        ? "text-[#B91C1C]"
                                        : "text-emerald-700"
                                    }
                                  >
                                    {tx.ground_truth_fraud === 1 ? "isFraud = 1" : "isFraud = 0"}
                                  </strong>
                                </div>
                              )}
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
};
