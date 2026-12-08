import React from "react";
import { RotateCcw, SlidersHorizontal } from "lucide-react";
import { EvaluationMetricsResponse } from "../types";

interface EvaluationViewProps {
  metrics: EvaluationMetricsResponse | null;
  threshold: number;
  isLoading: boolean;
  onThresholdChange: (val: number) => void;
}

export const EvaluationView: React.FC<EvaluationViewProps> = ({
  metrics,
  threshold,
  isLoading,
  onThresholdChange,
}) => {
  if (!metrics) {
    return (
      <div className="rounded-lg border border-[#E2E8F0] bg-white p-8 text-center text-xs text-[#475569]">
        Loading model evaluation metrics...
      </div>
    );
  }

  const { confusion_matrix: cm, risk_tier_counts: tiers, curve_points } = metrics;
  const total = cm.tn + cm.fp + cm.fn + cm.tp;
  const pct = (n: number) => (total > 0 ? ((n / total) * 100).toFixed(2) : "0.00");

  // SVG chart dimensions
  const W = 560;
  const H = 220;
  const PAD_L = 42;
  const PAD_R = 16;
  const PAD_T = 16;
  const PAD_B = 28;
  const plotW = W - PAD_L - PAD_R;
  const plotH = H - PAD_T - PAD_B;

  const toX = (t: number) => PAD_L + ((t - 0.1) / (0.95 - 0.1)) * plotW;
  const toY = (v: number) => PAD_T + (1 - v) * plotH;

  const buildPath = (getter: (pt: (typeof curve_points)[number]) => number) =>
    curve_points
      .map((pt, idx) => `${idx === 0 ? "M" : "L"} ${toX(pt.threshold).toFixed(1)} ${toY(getter(pt)).toFixed(1)}`)
      .join(" ");

  const activeX = toX(Math.min(0.95, Math.max(0.1, threshold)));

  return (
    <div className="space-y-5">
      {/* Header & Threshold Control Card */}
      <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <SlidersHorizontal className="h-4 w-4 text-[#0284C7]" />
              <h2 className="text-sm font-bold text-[#0F172A]">
                Classification Threshold &amp; Evaluation Metrics
              </h2>
              <span
                className={`rounded border px-2 py-0.5 text-[10px] font-bold uppercase ${
                  metrics.mode === "real"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-orange-200 bg-[#FFEDD5] text-[#C2410C]"
                }`}
              >
                {metrics.mode === "real" ? "Test Parquet Evaluated" : "Mock Fallback Data"}
              </span>
            </div>
            <p className="mt-1 text-xs text-[#475569] tabular-nums">
              Evaluated across {metrics.dataset_size.toLocaleString()} transactions (
              {metrics.fraud_count.toLocaleString()} fraud •{" "}
              {metrics.legit_count.toLocaleString()} legitimate). Adjust the threshold to inspect the
              Precision–Recall trade-off in real time.
            </p>
          </div>

          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <div className="w-full sm:w-64">
              <div className="flex items-center justify-between text-xs font-semibold text-[#0F172A] tabular-nums">
                <span>Threshold: {(threshold * 100).toFixed(1)}%</span>
                <span className="text-[11px] font-normal text-[#64748B]">
                  ({threshold.toFixed(4)})
                </span>
              </div>
              <input
                type="range"
                min={0.1}
                max={0.95}
                step={0.01}
                value={threshold}
                onChange={(e) => onThresholdChange(Number(e.target.value))}
                className="mt-1.5 w-full"
              />
            </div>

            <button
              type="button"
              onClick={() => onThresholdChange(metrics.optimal_threshold)}
              className="inline-flex items-center justify-center gap-1.5 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-xs font-semibold text-[#0F172A] hover:border-[#0284C7] hover:text-[#0284C7] whitespace-nowrap"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Optimal F1 ({(metrics.optimal_threshold * 100).toFixed(1)}%)
            </button>
          </div>
        </div>
      </section>

      {/* Top 4 Metric Cards */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[
          {
            label: "PR-AUC (Average Precision)",
            value: metrics.pr_auc.toFixed(4),
            sub: "Threshold-independent ranking quality",
            accent: "text-[#0284C7]",
          },
          {
            label: "Precision",
            value: `${(metrics.precision * 100).toFixed(2)}%`,
            sub: `${cm.tp.toLocaleString()} TP / ${(cm.tp + cm.fp).toLocaleString()} Flagged`,
            accent: "text-[#0F172A]",
          },
          {
            label: "Recall (Detection Rate)",
            value: `${(metrics.recall * 100).toFixed(2)}%`,
            sub: `${cm.tp.toLocaleString()} TP / ${metrics.fraud_count.toLocaleString()} Actual Fraud`,
            accent: "text-[#0F172A]",
          },
          {
            label: "F1-Score",
            value: metrics.f1_score.toFixed(4),
            sub: isLoading ? "Updating..." : "Harmonic mean of Precision & Recall",
            accent: "text-emerald-700",
          },
        ].map((card) => (
          <div
            key={card.label}
            className="rounded-lg border border-[#E2E8F0] bg-white p-4 shadow-sm"
          >
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              {card.label}
            </div>
            <div className={`mt-1.5 font-mono text-2xl font-bold tabular-nums ${card.accent}`}>
              {card.value}
            </div>
            <div className="mt-1 text-[11px] text-[#475569] tabular-nums">{card.sub}</div>
          </div>
        ))}
      </div>

      {/* Confusion Matrix + Threshold Curve */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Confusion Matrix */}
        <section className="lg:col-span-5 rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-sm">
          <h3 className="text-sm font-bold text-[#0F172A]">Confusion Matrix</h3>
          <p className="mt-0.5 text-xs text-[#475569]">
            Predicted vs. Actual labels at threshold {threshold.toFixed(4)}
          </p>

          <div className="mt-4 grid grid-cols-3 gap-2 text-center text-xs">
            <div />
            <div className="rounded bg-[#F8FAFC] py-1.5 text-[11px] font-semibold text-[#475569]">
              Pred: Legit (0)
            </div>
            <div className="rounded bg-[#F8FAFC] py-1.5 text-[11px] font-semibold text-[#475569]">
              Pred: Fraud (1)
            </div>

            <div className="flex items-center justify-center rounded bg-[#F8FAFC] px-2 py-3 text-[11px] font-semibold text-[#475569]">
              Actual: Legit (0)
            </div>
            <div className="rounded-md border border-emerald-200 bg-emerald-50/70 p-3">
              <div className="text-[10px] font-bold uppercase text-emerald-800">True Negative</div>
              <div className="mt-1 font-mono text-lg font-bold text-[#0F172A] tabular-nums">
                {cm.tn.toLocaleString()}
              </div>
              <div className="text-[11px] text-[#475569] tabular-nums">{pct(cm.tn)}%</div>
            </div>
            <div className="rounded-md border border-orange-200 bg-[#FFEDD5]/70 p-3">
              <div className="text-[10px] font-bold uppercase text-[#C2410C]">False Positive</div>
              <div className="mt-1 font-mono text-lg font-bold text-[#0F172A] tabular-nums">
                {cm.fp.toLocaleString()}
              </div>
              <div className="text-[11px] text-[#475569] tabular-nums">{pct(cm.fp)}%</div>
            </div>

            <div className="flex items-center justify-center rounded bg-[#F8FAFC] px-2 py-3 text-[11px] font-semibold text-[#475569]">
              Actual: Fraud (1)
            </div>
            <div className="rounded-md border border-red-200 bg-[#FEE2E2]/70 p-3">
              <div className="text-[10px] font-bold uppercase text-[#B91C1C]">False Negative</div>
              <div className="mt-1 font-mono text-lg font-bold text-[#0F172A] tabular-nums">
                {cm.fn.toLocaleString()}
              </div>
              <div className="text-[11px] text-[#475569] tabular-nums">{pct(cm.fn)}%</div>
            </div>
            <div className="rounded-md border border-sky-200 bg-sky-50/80 p-3">
              <div className="text-[10px] font-bold uppercase text-[#0284C7]">True Positive</div>
              <div className="mt-1 font-mono text-lg font-bold text-[#0F172A] tabular-nums">
                {cm.tp.toLocaleString()}
              </div>
              <div className="text-[11px] text-[#475569] tabular-nums">{pct(cm.tp)}%</div>
            </div>
          </div>

          {/* Risk Tier Distribution */}
          <div className="mt-5 border-t border-[#E2E8F0] pt-4">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              Hybrid Risk Tier Distribution
            </div>
            <div className="mt-2.5 grid grid-cols-3 gap-2 text-center">
              <div className="rounded border border-emerald-200 bg-emerald-50/60 px-2 py-2">
                <div className="text-[10px] font-bold text-emerald-800">LOW RISK</div>
                <div className="mt-0.5 font-mono text-sm font-bold text-[#0F172A] tabular-nums">
                  {tiers.low.toLocaleString()}
                </div>
              </div>
              <div className="rounded border border-orange-200 bg-[#FFEDD5]/60 px-2 py-2">
                <div className="text-[10px] font-bold text-[#C2410C]">MEDIUM RISK</div>
                <div className="mt-0.5 font-mono text-sm font-bold text-[#0F172A] tabular-nums">
                  {tiers.medium.toLocaleString()}
                </div>
              </div>
              <div className="rounded border border-red-200 bg-[#FEE2E2]/60 px-2 py-2">
                <div className="text-[10px] font-bold text-[#B91C1C]">HIGH RISK</div>
                <div className="mt-0.5 font-mono text-sm font-bold text-[#0F172A] tabular-nums">
                  {tiers.high.toLocaleString()}
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Precision / Recall / F1 vs Threshold Chart */}
        <section className="lg:col-span-7 rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-[#0F172A]">
                Precision, Recall &amp; F1-Score vs. Classification Threshold
              </h3>
              <p className="text-xs text-[#475569]">
                Vertical sky-blue marker tracks your active threshold ({threshold.toFixed(2)}).
              </p>
            </div>
            <div className="flex items-center gap-3 text-[11px] font-semibold">
              <span className="inline-flex items-center gap-1.5 text-[#0284C7]">
                <span className="h-2 w-3 rounded-sm bg-[#0284C7]" /> Precision
              </span>
              <span className="inline-flex items-center gap-1.5 text-[#C2410C]">
                <span className="h-2 w-3 rounded-sm bg-[#C2410C]" /> Recall
              </span>
              <span className="inline-flex items-center gap-1.5 text-emerald-700">
                <span className="h-2 w-3 rounded-sm bg-emerald-600" /> F1-Score
              </span>
            </div>
          </div>

          <div className="mt-3 overflow-x-auto">
            <svg viewBox={`0 0 ${W} ${H}`} className="w-full min-w-[440px]">
              {/* Horizontal Gridlines */}
              {[0, 0.25, 0.5, 0.75, 1.0].map((v) => (
                <g key={v}>
                  <line
                    x1={PAD_L}
                    x2={W - PAD_R}
                    y1={toY(v)}
                    y2={toY(v)}
                    stroke="#E2E8F0"
                    strokeDasharray={v === 0 ? undefined : "3 3"}
                  />
                  <text
                    x={PAD_L - 8}
                    y={toY(v) + 4}
                    textAnchor="end"
                    fontSize="10"
                    fill="#64748B"
                    className="font-mono"
                  >
                    {Math.round(v * 100)}%
                  </text>
                </g>
              ))}

              {/* X-axis ticks */}
              {[0.1, 0.3, 0.5, 0.7, 0.9].map((t) => (
                <text
                  key={t}
                  x={toX(t)}
                  y={H - 8}
                  textAnchor="middle"
                  fontSize="10"
                  fill="#64748B"
                  className="font-mono"
                >
                  {t.toFixed(1)}
                </text>
              ))}

              {/* Curves */}
              {curve_points.length > 1 && (
                <>
                  <path
                    d={buildPath((p) => p.precision)}
                    fill="none"
                    stroke="#0284C7"
                    strokeWidth="2.2"
                  />
                  <path
                    d={buildPath((p) => p.recall)}
                    fill="none"
                    stroke="#C2410C"
                    strokeWidth="2.2"
                  />
                  <path
                    d={buildPath((p) => p.f1)}
                    fill="none"
                    stroke="#059669"
                    strokeWidth="2.2"
                  />
                </>
              )}

              {/* Active Threshold Vertical Marker */}
              <line
                x1={activeX}
                x2={activeX}
                y1={PAD_T}
                y2={H - PAD_B}
                stroke="#0284C7"
                strokeWidth="1.5"
                strokeDasharray="4 3"
              />
              <circle cx={activeX} cy={toY(metrics.precision)} r="4" fill="#0284C7" />
              <circle cx={activeX} cy={toY(metrics.recall)} r="4" fill="#C2410C" />
              <circle cx={activeX} cy={toY(metrics.f1_score)} r="4" fill="#059669" />
            </svg>
          </div>
        </section>
      </div>
    </div>
  );
};
