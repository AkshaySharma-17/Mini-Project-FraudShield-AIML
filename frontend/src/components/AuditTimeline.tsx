import React from "react";
import { Clock, Lock, PhoneCall, ShieldAlert, Unlock } from "lucide-react";
import { AuditLogEntry } from "../types";

interface AuditTimelineProps {
  entries: AuditLogEntry[];
  frozenAccounts: string[];
  onUnfreezeAccount: (cardAccountId: string) => Promise<void>;
}

const eventStyle = (type: AuditLogEntry["event_type"]) => {
  switch (type) {
    case "ACCOUNT_FROZEN":
    case "PIN_LOCKOUT_TRIGGER":
      return {
        badge: "border-red-200 bg-[#FEE2E2] text-[#B91C1C]",
        icon: <Lock className="h-3.5 w-3.5 text-[#B91C1C]" />,
        label: type === "PIN_LOCKOUT_TRIGGER" ? "PIN > 4 BREACH" : "ACCOUNT FROZEN",
      };
    case "ACCOUNT_UNFROZEN":
      return {
        badge: "border-emerald-200 bg-emerald-50 text-emerald-800",
        icon: <Unlock className="h-3.5 w-3.5 text-emerald-700" />,
        label: "UNFROZEN / RESET",
      };
    case "AI_CALL_COMPLETED":
      return {
        badge: "border-sky-200 bg-sky-50 text-[#0284C7]",
        icon: <PhoneCall className="h-3.5 w-3.5 text-[#0284C7]" />,
        label: "AI CALL SENT",
      };
    default:
      return {
        badge: "border-orange-200 bg-[#FFEDD5] text-[#C2410C]",
        icon: <ShieldAlert className="h-3.5 w-3.5 text-[#C2410C]" />,
        label: "FLAGGED",
      };
  }
};

export const AuditTimeline: React.FC<AuditTimelineProps> = ({
  entries,
  frozenAccounts,
  onUnfreezeAccount,
}) => {
  return (
    <section className="rounded-lg border border-[#E2E8F0] bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] px-4 py-3">
        <div className="flex items-center gap-2">
          <Clock className="h-4 w-4 text-[#0284C7]" />
          <h2 className="text-sm font-semibold text-[#0F172A]">
            Incident &amp; Security Audit Timeline
          </h2>
        </div>

        {frozenAccounts.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            {frozenAccounts.map((acct) => (
              <button
                key={acct}
                type="button"
                onClick={() => onUnfreezeAccount(acct)}
                className="inline-flex items-center gap-1 rounded border border-red-200 bg-[#FEE2E2] px-2 py-0.5 text-[11px] font-semibold text-[#B91C1C] hover:bg-red-200/70"
                title="Click to verify identity and unfreeze account"
              >
                <Lock className="h-3 w-3" />
                {acct} (Unfreeze)
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="max-h-72 divide-y divide-[#E2E8F0] overflow-y-auto">
        {entries.map((entry) => {
          const st = eventStyle(entry.event_type);
          return (
            <div key={entry.id} className="flex items-start gap-3 px-4 py-2.5 text-xs">
              <div className="mt-0.5 shrink-0">{st.icon}</div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`rounded border px-1.5 py-0.2 text-[10px] font-bold ${st.badge}`}>
                    {st.label}
                  </span>
                  <span className="font-mono font-semibold text-[#0F172A]">
                    {entry.card_account_id}
                  </span>
                  {entry.transaction_id && (
                    <span className="font-mono text-[11px] text-[#64748B]">
                      {entry.transaction_id}
                    </span>
                  )}
                  <span className="ml-auto font-mono text-[11px] text-[#64748B] tabular-nums">
                    {entry.timestamp}
                  </span>
                </div>
                <p className="mt-1 text-[#475569]">{entry.summary}</p>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
};
