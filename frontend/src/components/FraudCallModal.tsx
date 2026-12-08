import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  Lock,
  PhoneCall,
  PhoneOff,
  RotateCcw,
  ShieldAlert,
  Unlock,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { TransactionRecord } from "../types";

type CallStage = "idle" | "dialing" | "connected" | "speaking" | "frozen" | "completed";

interface FraudCallModalProps {
  transaction: TransactionRecord | null;
  isFrozen: boolean;
  onClose: () => void;
  onFreezeAccount: (tx: TransactionRecord, reason: string) => Promise<void>;
  onUnfreezeAccount: (cardAccountId: string) => Promise<void>;
  onCallCompleted: (tx: TransactionRecord) => Promise<void>;
}

const CALL_STAGES: Array<{ key: CallStage; label: string }> = [
  { key: "dialing", label: "Dialing" },
  { key: "connected", label: "Connected" },
  { key: "speaking", label: "AI Voice Alert" },
  { key: "frozen", label: "Account Frozen" },
  { key: "completed", label: "Call Completed" },
];

export const FraudCallModal: React.FC<FraudCallModalProps> = ({
  transaction,
  isFrozen,
  onClose,
  onFreezeAccount,
  onUnfreezeAccount,
  onCallCompleted,
}) => {
  const [stage, setStage] = useState<CallStage>("idle");
  const [muted, setMuted] = useState(false);
  const [activeLineIdx, setActiveLineIdx] = useState<number>(-1);
  const [elapsedSec, setElapsedSec] = useState(0);
  const timersRef = useRef<number[]>([]);
  const freezeTriggeredRef = useRef(false);
  const callCompletedRef = useRef(false);

  const primaryReason = useMemo(() => {
    if (!transaction) return "";
    const pinReason = transaction.reason_codes.find((r) => r.code === "PIN_BREACH_GT_4");
    if (pinReason) return pinReason.label;
    return (
      transaction.reason_codes[0]?.label ??
      "high-risk micro-transaction anomaly detected by our hybrid engine"
    );
  }, [transaction]);

  const transcriptLines = useMemo(() => {
    if (!transaction) return [];
    const pinSentence =
      transaction.failed_pin_attempts > 4
        ? `We also detected ${transaction.failed_pin_attempts} consecutive incorrect PIN attempts on this card.`
        : `Our hybrid risk engine flagged a risk score of ${transaction.final_risk_score} out of 100 due to ${primaryReason.toLowerCase()}.`;

    return [
      `Hello. This is an automated security alert from Fraud Shield Protection Services regarding card account ${transaction.card_account_id}.`,
      `At ${transaction.timestamp}, we intercepted a suspicious micro-transaction of $${transaction.amount.toFixed(
        2
      )} on ${transaction.channel}.`,
      pinSentence,
      `To protect your funds from unauthorized execution, your account ${transaction.card_account_id} is now temporarily frozen under Security Lock.`,
      `If you did not authorize this activity, no further action is needed. Please verify your identity in the Fraud Shield console to restore access.`,
    ];
  }, [transaction, primaryReason]);

  const clearAllTimers = () => {
    timersRef.current.forEach((id) => window.clearTimeout(id));
    timersRef.current = [];
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
  };

  useEffect(() => {
    if (!transaction) {
      clearAllTimers();
      setStage("idle");
      setActiveLineIdx(-1);
      setElapsedSec(0);
      return;
    }
    // Auto-start call sequence whenever opened for a flagged transaction
    startCallSequence();
    return () => {
      clearAllTimers();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [transaction?.transaction_id]);

  // Call duration timer
  useEffect(() => {
    if (stage === "idle" || stage === "completed") return;
    const interval = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(interval);
  }, [stage]);

  // Stop speech immediately if user mutes mid-call
  useEffect(() => {
    if (muted && typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
  }, [muted]);

  const speakTranscript = (lines: string[], isMuted: boolean) => {
    if (isMuted || typeof window === "undefined" || !("speechSynthesis" in window)) {
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const fullText = lines.join(" ");
      const utterance = new SpeechSynthesisUtterance(fullText);
      utterance.rate = 1.02;
      utterance.pitch = 1.0;
      const voices = window.speechSynthesis.getVoices();
      const preferred =
        voices.find((v) => v.lang.startsWith("en") && v.name.toLowerCase().includes("natural")) ||
        voices.find((v) => v.lang.startsWith("en"));
      if (preferred) utterance.voice = preferred;
      window.speechSynthesis.speak(utterance);
    } catch {
      // Graceful fallback: transcript timer still advances cleanly
    }
  };

  const startCallSequence = () => {
    if (!transaction) return;
    clearAllTimers();
    freezeTriggeredRef.current = false;
    callCompletedRef.current = false;
    setElapsedSec(0);
    setActiveLineIdx(-1);
    setStage("dialing");

    const t1 = window.setTimeout(() => {
      setStage("connected");
    }, 1100);

    const t2 = window.setTimeout(() => {
      setStage("speaking");
      setActiveLineIdx(0);
      speakTranscript(transcriptLines, muted);
    }, 2100);

    const t3 = window.setTimeout(() => setActiveLineIdx(1), 4600);
    const t4 = window.setTimeout(() => setActiveLineIdx(2), 7400);

    const t5 = window.setTimeout(async () => {
      setActiveLineIdx(3);
      setStage("frozen");
      if (!freezeTriggeredRef.current) {
        freezeTriggeredRef.current = true;
        await onFreezeAccount(transaction, primaryReason);
      }
    }, 10200);

    const t6 = window.setTimeout(() => setActiveLineIdx(4), 12600);

    const t7 = window.setTimeout(async () => {
      setStage("completed");
      if (!callCompletedRef.current) {
        callCompletedRef.current = true;
        await onCallCompleted(transaction);
      }
    }, 15000);

    timersRef.current.push(t1, t2, t3, t4, t5, t6, t7);
  };

  const handleEndEarly = async () => {
    clearAllTimers();
    if (transaction && !freezeTriggeredRef.current) {
      freezeTriggeredRef.current = true;
      await onFreezeAccount(transaction, primaryReason);
    }
    setStage("completed");
  };

  if (!transaction) return null;

  const currentStageIdx = CALL_STAGES.findIndex((s) => s.key === stage);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="fraud-call-title"
    >
      <div className="w-full max-w-2xl overflow-hidden rounded-xl border border-[#E2E8F0] bg-white shadow-xl">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-[#E2E8F0] bg-[#F8FAFC] px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-[#FEE2E2] text-[#B91C1C]">
              <ShieldAlert className="h-4 w-4" />
            </div>
            <div>
              <h3 id="fraud-call-title" className="text-sm font-bold text-[#0F172A]">
                Automated AI Fraud Response &amp; Account Protection
              </h3>
              <p className="text-[11px] text-[#475569]">
                Target: <span className="font-mono font-semibold">{transaction.card_account_id}</span> •
                Txn <span className="font-mono">{transaction.transaction_id}</span> • Risk{" "}
                <span className="font-bold text-[#B91C1C] tabular-nums">
                  {transaction.final_risk_score}/100
                </span>
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => {
              clearAllTimers();
              onClose();
            }}
            className="rounded-md p-1.5 text-[#475569] hover:bg-slate-200/60 hover:text-[#0F172A]"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          {/* Step 1: Outbound Call Dialer & Live State */}
          <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <div
                  className={`flex h-10 w-10 items-center justify-center rounded-full border ${
                    stage === "completed"
                      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                      : "border-sky-200 bg-sky-50 text-[#0284C7]"
                  }`}
                >
                  <PhoneCall className="h-4 w-4" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-[#0F172A]">
                      Outbound Security Call to {transaction.masked_phone}
                    </span>
                    <span className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#475569] tabular-nums">
                      00:{String(elapsedSec).padStart(2, "0")}
                    </span>
                  </div>
                  <p className="text-[11px] text-[#475569]">
                    Simulated customer notification channel • Web Speech API synthesis
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setMuted((m) => !m)}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#0F172A] hover:bg-[#F8FAFC]"
                >
                  {muted ? (
                    <>
                      <VolumeX className="h-3.5 w-3.5 text-[#C2410C]" />
                      Muted
                    </>
                  ) : (
                    <>
                      <Volume2 className="h-3.5 w-3.5 text-[#0284C7]" />
                      Voice On
                    </>
                  )}
                </button>

                <button
                  type="button"
                  onClick={startCallSequence}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#0284C7] bg-[#0284C7] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#0369A1]"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  {stage === "completed" ? "Replay AI Alert Call" : "Restart Call"}
                </button>

                {stage !== "completed" && stage !== "idle" && (
                  <button
                    type="button"
                    onClick={handleEndEarly}
                    className="inline-flex items-center gap-1 rounded-md border border-red-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-[#B91C1C] hover:bg-[#FEE2E2]"
                  >
                    <PhoneOff className="h-3.5 w-3.5" />
                    End &amp; Freeze Now
                  </button>
                )}
              </div>
            </div>

            {/* 5-Stage Progress Stepper */}
            <div className="mt-4 grid grid-cols-5 gap-1.5">
              {CALL_STAGES.map((st, idx) => {
                const isDone = currentStageIdx > idx || stage === "completed";
                const isActive = currentStageIdx === idx && stage !== "completed";
                return (
                  <div
                    key={st.key}
                    className={`rounded border px-2 py-1.5 text-center text-[11px] font-semibold transition-colors ${
                      isActive
                        ? "border-[#0284C7] bg-sky-50 text-[#0284C7]"
                        : isDone
                        ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                        : "border-[#E2E8F0] bg-white text-[#64748B]"
                    }`}
                  >
                    <div className="truncate">{st.label}</div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Step 2: Live Synchronized AI Voice Transcript */}
          <div className="rounded-lg border border-[#E2E8F0] bg-white">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-2.5">
              <span className="text-xs font-semibold text-[#0F172A]">
                Live Synchronized AI Voice Script
              </span>
              <span className="text-[11px] text-[#64748B]">
                {stage === "speaking" || stage === "frozen"
                  ? "Speaking alert..."
                  : stage === "completed"
                  ? "Transcript complete"
                  : "Connecting voice channel..."}
              </span>
            </div>
            <div className="max-h-52 space-y-2 overflow-y-auto p-4">
              {transcriptLines.map((line, i) => {
                const isCurrent = i === activeLineIdx;
                const isSpoken = activeLineIdx > i || stage === "completed";
                return (
                  <div
                    key={i}
                    className={`rounded-md border px-3 py-2 text-xs leading-relaxed transition-colors ${
                      isCurrent
                        ? "border-[#0284C7] bg-sky-50/70 font-medium text-[#0F172A]"
                        : isSpoken
                        ? "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]"
                        : "border-transparent bg-white text-[#94A3B8]"
                    }`}
                  >
                    {line}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Step 3: Instant Account Freeze Status & Demo Reset */}
          <div
            className={`flex flex-col gap-3 rounded-lg border p-4 sm:flex-row sm:items-center sm:justify-between ${
              isFrozen
                ? "border-red-300 bg-[#FEE2E2]/60"
                : "border-[#E2E8F0] bg-[#F8FAFC]"
            }`}
          >
            <div className="flex items-start gap-2.5">
              {isFrozen ? (
                <Lock className="mt-0.5 h-4 w-4 shrink-0 text-[#B91C1C]" />
              ) : (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#0284C7]" />
              )}
              <div>
                <div className="text-xs font-bold text-[#0F172A]">
                  Account Status:{" "}
                  {isFrozen ? (
                    <span className="text-[#B91C1C]">FROZEN (Security Lock)</span>
                  ) : (
                    <span className="text-[#0284C7]">Lock Pending Call Confirmation...</span>
                  )}
                </div>
                <p className="text-[11px] text-[#475569]">
                  {isFrozen
                    ? "All outgoing micro-transactions on this card/account are blocked and logged in the Incident Audit Timeline."
                    : "Account will automatically lock during the AI Voice Alert sequence."}
                </p>
              </div>
            </div>

            {isFrozen && (
              <button
                type="button"
                onClick={() => onUnfreezeAccount(transaction.card_account_id)}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-xs font-semibold text-[#0F172A] shadow-sm hover:bg-[#F8FAFC]"
              >
                <Unlock className="h-3.5 w-3.5 text-[#0284C7]" />
                Unfreeze Account (Demo Reset)
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
