import React, { useRef, useState } from "react";
import { CheckCircle2, Database, RotateCcw, UploadCloud, XCircle } from "lucide-react";
import { EngineMode, SystemStatusResponse } from "../types";

interface ArtifactsPanelProps {
  status: SystemStatusResponse | null;
  onSwitchMode: (mode: EngineMode) => Promise<void>;
  onUploadArtifacts: (files: File[]) => Promise<void>;
  onResetArtifacts: () => Promise<void>;
}

export const ArtifactsPanel: React.FC<ArtifactsPanelProps> = ({
  status,
  onSwitchMode,
  onUploadArtifacts,
  onResetArtifacts,
}) => {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setUploading(true);
    setMessage(null);
    setError(null);
    try {
      await onUploadArtifacts(Array.from(fileList));
      setMessage(`Uploaded & reloaded ${fileList.length} artifact file(s) into the hybrid engine.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload artifact files.");
    } finally {
      setUploading(false);
    }
  };

  const handleReset = async () => {
    setUploading(true);
    setMessage(null);
    setError(null);
    try {
      await onResetArtifacts();
      setMessage("Restored workspace default models and processed test dataset.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset artifacts.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Mode Switch & Summary */}
      <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <Database className="h-4 w-4 text-[#0284C7]" />
              <h2 className="text-sm font-bold text-[#0F172A]">
                Trained Model Artifacts &amp; Engine Mode
              </h2>
            </div>
            <p className="mt-1 text-xs text-[#475569]">
              Connected XGBoost + Isolation Forest artifacts and processed IEEE-CIS test parquet files.
            </p>
          </div>

          <div className="inline-flex rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-1">
            <button
              type="button"
              disabled={!status?.model_loaded}
              onClick={() => onSwitchMode("real")}
              className="rounded bg-[#0284C7] px-3 py-1.5 text-xs font-semibold text-white shadow-sm disabled:opacity-40"
            >
              Live Hybrid Model (XGBoost + IF)
            </button>
          </div>
        </div>

        {status && (
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3">
              <div className="text-[11px] font-medium text-[#64748B]">Features Aligned</div>
              <div className="mt-0.5 font-mono text-base font-bold text-[#0F172A] tabular-nums">
                {status.feature_count}
              </div>
            </div>
            <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3">
              <div className="text-[11px] font-medium text-[#64748B]">Test Dataset Rows</div>
              <div className="mt-0.5 font-mono text-base font-bold text-[#0F172A] tabular-nums">
                {status.test_dataset_rows.toLocaleString()}
              </div>
            </div>
            <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3">
              <div className="text-[11px] font-medium text-[#64748B]">Micro-Txns (&le; $25)</div>
              <div className="mt-0.5 font-mono text-base font-bold text-[#0F172A] tabular-nums">
                {status.micro_txns_count.toLocaleString()}
              </div>
            </div>
            <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3">
              <div className="text-[11px] font-medium text-[#64748B]">Best F1 Threshold</div>
              <div className="mt-0.5 font-mono text-base font-bold text-[#0284C7] tabular-nums">
                {status.optimal_threshold.toFixed(4)}
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Artifact Inventory + Upload */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <section className="lg:col-span-7 rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-sm">
          <h3 className="text-sm font-bold text-[#0F172A]">Connected Pipeline Artifacts</h3>
          <p className="mt-0.5 text-xs text-[#475569]">
            Auto-discovered from <code className="font-mono text-[#0F172A]">models/</code> and{" "}
            <code className="font-mono text-[#0F172A]">data/processed/</code>.
          </p>

          <div className="mt-4 divide-y divide-[#E2E8F0] rounded-md border border-[#E2E8F0]">
            {(status?.artifacts ?? []).map((art) => (
              <div
                key={art.filename}
                className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-xs"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-[#0F172A]">{art.name}</span>
                    <span className="font-mono text-[11px] text-[#64748B]">{art.filename}</span>
                  </div>
                  <div className="text-[11px] text-[#475569]">{art.detail}</div>
                </div>
                {art.loaded ? (
                  <span className="inline-flex items-center gap-1 rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                    <CheckCircle2 className="h-3 w-3" />
                    LOADED
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 rounded border border-orange-200 bg-[#FFEDD5] px-2 py-0.5 text-[10px] font-bold text-[#C2410C]">
                    <XCircle className="h-3 w-3" />
                    MISSING
                  </span>
                )}
              </div>
            ))}
          </div>
        </section>

        <section className="lg:col-span-5 rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-sm flex flex-col justify-between">
          <div>
            <h3 className="text-sm font-bold text-[#0F172A]">Upload / Swap Model &amp; Test Files</h3>
            <p className="mt-0.5 text-xs text-[#475569]">
              Select one or more trained artifacts (<code className="font-mono">xgb_model.joblib</code>,{" "}
              <code className="font-mono">iforest_model.joblib</code>,{" "}
              <code className="font-mono">scaler.joblib</code>,{" "}
              <code className="font-mono">encoder.joblib</code>,{" "}
              <code className="font-mono">feature_names.joblib</code>,{" "}
              <code className="font-mono">best_threshold.joblib</code>,{" "}
              <code className="font-mono">X_test.parquet</code>,{" "}
              <code className="font-mono">y_test.parquet</code>).
            </p>

            <div
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                handleFiles(e.dataTransfer.files);
              }}
              onClick={() => inputRef.current?.click()}
              className="mt-4 flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed border-[#CBD5E1] bg-[#F8FAFC] px-4 py-8 text-center transition-colors hover:border-[#0284C7] hover:bg-sky-50/30"
            >
              <UploadCloud className="h-7 w-7 text-[#0284C7]" />
              <p className="mt-2 text-xs font-semibold text-[#0F172A]">
                {uploading ? "Uploading & Reloading Pipeline..." : "Click or drag artifact files here"}
              </p>
              <p className="mt-1 text-[11px] text-[#64748B]">
                Supports .joblib and .parquet files
              </p>
              <input
                ref={inputRef}
                type="file"
                multiple
                accept=".joblib,.parquet"
                className="hidden"
                onChange={(e) => handleFiles(e.target.files)}
              />
            </div>

            {message && (
              <div className="mt-3 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-800">
                {message}
              </div>
            )}
            {error && (
              <div className="mt-3 rounded-md border border-red-200 bg-[#FEE2E2] px-3 py-2 text-xs font-medium text-[#B91C1C]">
                {error}
              </div>
            )}
          </div>

          <div className="mt-4 border-t border-[#E2E8F0] pt-4">
            <button
              type="button"
              disabled={uploading}
              onClick={handleReset}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-xs font-semibold text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5 text-[#475569]" />
              Reset to Workspace Default Models
            </button>
          </div>
        </section>
      </div>
    </div>
  );
};
