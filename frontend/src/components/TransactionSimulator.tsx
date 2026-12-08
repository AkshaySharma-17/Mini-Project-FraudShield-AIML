import React, { useState } from "react";
import { AlertTriangle, Play, ShieldAlert, Sliders } from "lucide-react";
import { SimulateTransactionRequest } from "../types";

interface TransactionSimulatorProps {
  activeThreshold: number;
  isSubmitting: boolean;
  onSimulate: (payload: SimulateTransactionRequest) => Promise<void>;
}

const PRESETS: Array<{
  id: string;
  label: string;
  badge: string;
  badgeStyle: string;
  values: Omit<SimulateTransactionRequest, "threshold">;
}> = [
  {
    id: "low",
    label: "Low Risk (Allow)",
    badge: "LOW",
    badgeStyle: "bg-emerald-50 text-emerald-800 border-emerald-200",
    values: {
      amount: 4.95,
      card_mean_amt: 8.5,
      hour: 15,
      day_of_week: 2,
      time_since_last_txn_sec: 21600,
      txns_last_1hr: 0,
      txns_last_24hr: 1,
      failed_pin_attempts: 0,
      channel: "W",
      card_network: "visa",
      card_type: "debit",
      device_type: "mobile",
    },
  },
  {
    id: "medium",
    label: "Medium Risk (OTP)",
    badge: "MED",
    badgeStyle: "bg-[#FFEDD5] text-[#C2410C] border-orange-200",
    values: {
      amount: 14.2,
      card_mean_amt: 4.5,
      hour: 2,
      day_of_week: 5,
      time_since_last_txn_sec: 140,
      txns_last_1hr: 2,
      txns_last_24hr: 5,
      failed_pin_attempts: 3,
      channel: "C",
      card_network: "mastercard",
      card_type: "credit",
      device_type: "desktop",
    },
  },
  {
    id: "high",
    label: "High Risk (Fraud Alert)",
    badge: "HIGH",
    badgeStyle: "bg-[#FEE2E2] text-[#B91C1C] border-red-200",
    values: {
      amount: 24.8,
      card_mean_amt: 3.1,
      hour: 3,
      day_of_week: 6,
      time_since_last_txn_sec: 12,
      txns_last_1hr: 6,
      txns_last_24hr: 14,
      failed_pin_attempts: 2,
      channel: "C",
      card_network: "visa",
      card_type: "credit",
      device_type: "desktop",
    },
  },
  {
    id: "pin_breach",
    label: "4+ Wrong PINs Breach",
    badge: "PIN > 4",
    badgeStyle: "bg-[#FEE2E2] text-[#B91C1C] border-red-200",
    values: {
      amount: 6.5,
      card_mean_amt: 7.2,
      hour: 14,
      day_of_week: 3,
      time_since_last_txn_sec: 420,
      txns_last_1hr: 1,
      txns_last_24hr: 2,
      failed_pin_attempts: 5,
      channel: "W",
      card_network: "visa",
      card_type: "debit",
      device_type: "mobile",
    },
  },
];

export const TransactionSimulator: React.FC<TransactionSimulatorProps> = ({
  activeThreshold,
  isSubmitting,
  onSimulate,
}) => {
  const [form, setForm] = useState<Omit<SimulateTransactionRequest, "threshold">>(
    PRESETS[0].values
  );

  const ratio = form.card_mean_amt > 0 ? form.amount / form.card_mean_amt : 1;
  const pinRuleTriggered = form.failed_pin_attempts > 4;

  const applyPreset = (presetValues: Omit<SimulateTransactionRequest, "threshold">) => {
    setForm({ ...presetValues });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onSimulate({ ...form, threshold: activeThreshold });
  };

  const handleQuickTrigger = async (
    presetValues: Omit<SimulateTransactionRequest, "threshold">
  ) => {
    setForm({ ...presetValues });
    await onSimulate({ ...presetValues, threshold: activeThreshold });
  };

  return (
    <section className="rounded-lg border border-[#E2E8F0] bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] px-4 py-3">
        <div className="flex items-center gap-2">
          <Sliders className="h-4 w-4 text-[#0284C7]" />
          <h2 className="text-sm font-semibold text-[#0F172A]">
            Transaction Simulator &amp; PIN Rule Tester
          </h2>
        </div>
        <span className="text-[11px] font-medium text-[#475569] tabular-nums">
          Active Threshold: {(activeThreshold * 100).toFixed(1)}%
        </span>
      </div>

      <div className="p-4 space-y-4">
        {/* Quick One-Click Trigger Presets */}
        <div>
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            One-Click Scenario Triggers
          </p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {PRESETS.map((p) => (
              <button
                key={p.id}
                type="button"
                disabled={isSubmitting}
                onClick={() => handleQuickTrigger(p.values)}
                onMouseEnter={() => {}}
                className="flex items-center justify-between rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-2 text-left text-xs font-medium text-[#0F172A] transition-colors hover:border-[#0284C7] hover:bg-sky-50/40 disabled:opacity-50"
              >
                <span className="truncate pr-2">{p.label}</span>
                <span
                  className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-bold ${p.badgeStyle}`}
                >
                  {p.badge}
                </span>
              </button>
            ))}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {PRESETS.map((p) => (
              <button
                key={`${p.id}-load`}
                type="button"
                onClick={() => applyPreset(p.values)}
                className="text-[11px] text-[#0284C7] hover:underline"
              >
                Load {p.badge} fields
              </button>
            ))}
          </div>
        </div>

        {/* Detailed Parameter Form */}
        <form onSubmit={handleSubmit} className="space-y-3.5 border-t border-[#E2E8F0] pt-3.5">
          <div>
            <label className="block text-[11px] font-medium text-[#475569]">
              Transaction Amount ($)
            </label>
            <input
              type="number"
              step="0.01"
              min="0.1"
              max="50000"
              value={form.amount}
              onChange={(e) =>
                setForm({ ...form, amount: Math.max(0.1, Number(e.target.value) || 0.1) })
              }
              className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#0F172A] tabular-nums focus:border-[#0284C7] focus:outline-none focus:ring-1 focus:ring-[#0284C7]"
            />
          </div>

          <div className="flex items-center justify-between rounded bg-[#F8FAFC] px-2.5 py-1.5 text-[11px] text-[#475569] border border-[#E2E8F0]">
            <span>Amount vs. Baseline Ratio</span>
            <span
              className={`font-semibold tabular-nums ${
                ratio >= 3 ? "text-[#B91C1C]" : ratio >= 1.8 ? "text-[#C2410C]" : "text-[#0F172A]"
              }`}
            >
              {ratio.toFixed(2)}x historical mean
            </span>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="flex items-center justify-between text-[11px] font-medium text-[#475569]">
                <span>Hour of Day (UTC)</span>
                <span className="font-mono text-[#0F172A] tabular-nums">
                  {String(form.hour).padStart(2, "0")}:00
                </span>
              </label>
              <input
                type="range"
                min={0}
                max={23}
                value={form.hour}
                onChange={(e) => setForm({ ...form, hour: Number(e.target.value) })}
                className="mt-1.5 w-full"
              />
              <div className="flex justify-between text-[10px] text-[#64748B]">
                <span>00h (Night)</span>
                <span>12h</span>
                <span>23h</span>
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[#475569]">
                Time Since Last Txn (sec)
              </label>
              <input
                type="number"
                min="0"
                max="999999"
                value={form.time_since_last_txn_sec}
                onChange={(e) =>
                  setForm({
                    ...form,
                    time_since_last_txn_sec: Math.max(0, Number(e.target.value) || 0),
                  })
                }
                className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#0F172A] tabular-nums focus:border-[#0284C7] focus:outline-none focus:ring-1 focus:ring-[#0284C7]"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2.5">
            <div>
              <label className="block text-[11px] font-medium text-[#475569]">
                Txns (1 hr)
              </label>
              <input
                type="number"
                min="0"
                max="50"
                value={form.txns_last_1hr}
                onChange={(e) =>
                  setForm({ ...form, txns_last_1hr: Math.max(0, Number(e.target.value) || 0) })
                }
                className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-2 py-1.5 text-xs font-medium text-[#0F172A] tabular-nums focus:border-[#0284C7] focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[#475569]">
                Channel
              </label>
              <select
                value={form.channel}
                onChange={(e) => setForm({ ...form, channel: e.target.value })}
                className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-2 py-1.5 text-xs font-medium text-[#0F172A] focus:border-[#0284C7] focus:outline-none"
              >
                <option value="W">W (Web Micro-Pay)</option>
                <option value="C">C (Digital Checkout)</option>
                <option value="H">H (Mobile Wallet)</option>
                <option value="R">R (Recurring)</option>
                <option value="S">S (POS / Tap)</option>
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[#475569]">
                Device
              </label>
              <select
                value={form.device_type}
                onChange={(e) => setForm({ ...form, device_type: e.target.value })}
                className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-2 py-1.5 text-xs font-medium text-[#0F172A] focus:border-[#0284C7] focus:outline-none"
              >
                <option value="mobile">Mobile</option>
                <option value="desktop">Desktop</option>
              </select>
            </div>
          </div>

          {/* Failed PIN Attempts Control (0 - 6) */}
          <div
            className={`rounded-md border p-3 transition-colors ${
              pinRuleTriggered
                ? "border-red-300 bg-[#FEE2E2]/60"
                : form.failed_pin_attempts >= 3
                ? "border-orange-200 bg-[#FFEDD5]/60"
                : "border-[#E2E8F0] bg-[#F8FAFC]"
            }`}
          >
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-[#0F172A]">
                Failed PIN Attempts (0–6)
              </label>
              <span
                className={`rounded px-2 py-0.5 text-xs font-bold tabular-nums ${
                  pinRuleTriggered
                    ? "bg-[#B91C1C] text-white"
                    : form.failed_pin_attempts >= 3
                    ? "bg-[#C2410C] text-white"
                    : "bg-slate-200 text-[#0F172A]"
                }`}
              >
                {form.failed_pin_attempts} / 6
              </span>
            </div>

            <div className="mt-2 flex items-center gap-1.5">
              {[0, 1, 2, 3, 4, 5, 6].map((n) => (
                <button
                  key={n}
                  type="button"
                  onClick={() => setForm({ ...form, failed_pin_attempts: n })}
                  className={`flex-1 rounded border py-1 text-xs font-semibold tabular-nums transition-colors ${
                    form.failed_pin_attempts === n
                      ? n > 4
                        ? "border-[#B91C1C] bg-[#B91C1C] text-white"
                        : "border-[#0284C7] bg-[#0284C7] text-white"
                      : "border-[#E2E8F0] bg-white text-[#475569] hover:border-[#94A3B8]"
                  }`}
                >
                  {n}
                </button>
              ))}
            </div>

            {pinRuleTriggered ? (
              <div className="mt-2 flex items-start gap-1.5 text-[11px] font-medium text-[#B91C1C]">
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>
                  Rule Active (&gt; 4 incorrect PINs): Marks suspicious, adds PIN breach reason code,
                  elevates to HIGH risk, and launches AI Fraud Call &amp; Account Freeze.
                </span>
              </div>
            ) : form.failed_pin_attempts >= 3 ? (
              <div className="mt-2 flex items-start gap-1.5 text-[11px] font-medium text-[#C2410C]">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>3–4 failed PIN attempts will trigger elevated step-up verification.</span>
              </div>
            ) : (
              <p className="mt-1.5 text-[11px] text-[#64748B]">
                Values &gt; 4 automatically escalate to HIGH risk &amp; security freeze.
              </p>
            )}
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="flex w-full items-center justify-center gap-2 rounded-md bg-[#0284C7] px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-[#0369A1] disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Play className="h-3.5 w-3.5" />
            {isSubmitting ? "Scoring with Hybrid Engine..." : "Evaluate & Stream Transaction"}
          </button>
        </form>
      </div>
    </section>
  );
};
