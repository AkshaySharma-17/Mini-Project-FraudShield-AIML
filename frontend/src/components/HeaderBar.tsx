import React from "react";
import { Activity, BarChart3, Lock } from "lucide-react";

export type ActiveTab = "operations" | "evaluation";

interface HeaderBarProps {
  activeTab: ActiveTab;
  onTabChange: (tab: ActiveTab) => void;
  frozenCount: number;
}

export const HeaderBar: React.FC<HeaderBarProps> = ({
  activeTab,
  onTabChange,
  frozenCount,
}) => {
  return (
    <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-white/95 backdrop-blur-sm">
      <div className="mx-auto max-w-[1440px] px-4 sm:px-6">
        <div className="flex flex-col gap-3 py-3.5 lg:flex-row lg:items-center lg:justify-between">
          {/* Left: Brand & Subtitle */}
          <div className="flex items-start sm:items-center">
            <div>
              <h1 className="text-lg font-bold tracking-tight text-[#0F172A]">
                Transaction fraud detection
              </h1>
              <p className="text-xs text-[#475569]">
                Real-Time Micro-Transaction Risk &amp; Automated Response Console
              </p>
            </div>
          </div>

          {/* Right: Frozen Counter */}
          <div className="flex flex-wrap items-center gap-2.5">
            {frozenCount > 0 && (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-red-200 bg-[#FEE2E2] px-2.5 py-1 text-xs font-semibold text-[#B91C1C] tabular-nums">
                <Lock className="h-3.5 w-3.5" />
                {frozenCount} Frozen {frozenCount === 1 ? "Account" : "Accounts"}
              </span>
            )}
          </div>
        </div>

        {/* Navigation Tabs */}
        <nav className="-mb-px flex items-center gap-1 overflow-x-auto" aria-label="Primary Views">
          <button
            type="button"
            onClick={() => onTabChange("operations")}
            className={`inline-flex items-center gap-2 border-b-2 px-3.5 py-2.5 text-xs font-semibold transition-colors whitespace-nowrap ${
              activeTab === "operations"
                ? "border-[#0284C7] text-[#0284C7]"
                : "border-transparent text-[#475569] hover:border-[#CBD5E1] hover:text-[#0F172A]"
            }`}
          >
            <Activity className="h-3.5 w-3.5" />
            Live Operations &amp; Simulator
          </button>

          <button
            type="button"
            onClick={() => onTabChange("evaluation")}
            className={`inline-flex items-center gap-2 border-b-2 px-3.5 py-2.5 text-xs font-semibold transition-colors whitespace-nowrap ${
              activeTab === "evaluation"
                ? "border-[#0284C7] text-[#0284C7]"
                : "border-transparent text-[#475569] hover:border-[#CBD5E1] hover:text-[#0F172A]"
            }`}
          >
            <BarChart3 className="h-3.5 w-3.5" />
            Model Evaluation &amp; Thresholds
          </button>
        </nav>
      </div>
    </header>
  );
};
