import { useRef, useState, type DragEvent } from "react";
import { api, ApiError } from "../api";
import { t } from "../i18n";
import type { IngestResponse, Lang } from "../types";
import { TiltCard3D } from "./TiltCard3D";

interface Props {
  lang: Lang;
  token: string;
  onOpenReviewDoc: (docId: number) => void;
  onOpenLedger: () => void;
  onIngestComplete: () => void;
}

export function UploadView({
  lang,
  token,
  onOpenReviewDoc,
  onOpenLedger,
  onIngestComplete,
}: Props) {
  const tr = t(lang);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [selectedName, setSelectedName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<IngestResponse | null>(null);

  const steps = [
    tr.stepFingerprint,
    tr.stepReaders,
    tr.stepRules,
    tr.stepMatch,
    tr.stepVerdict,
  ];

  async function processFile(file: File) {
    setError(null);
    setResult(null);
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError(tr.onlyPdfError);
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setError(tr.pdfTooLargeError);
      return;
    }
    setSelectedName(file.name);
    setUploading(true);
    try {
      const res = await api.ingestPdf(token, file);
      setResult(res);
      onIngestComplete();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : tr.uploadFailed);
    } finally {
      setUploading(false);
    }
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) void processFile(file);
  }

  const verdictAccent = (verdict: string) => {
    if (verdict === "AUTO_APPROVED" || verdict === "POSTED") {
      return "border-emerald-400/45 shadow-[0_0_32px_-10px_rgba(16,185,129,0.5)] text-emerald-200";
    }
    if (verdict === "REJECTED_DUPLICATE") {
      return "border-rose-400/45 shadow-[0_0_32px_-10px_rgba(244,63,94,0.5)] text-rose-200";
    }
    return "border-amber-400/45 shadow-[0_0_32px_-10px_rgba(245,158,11,0.5)] text-amber-200";
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-white">{tr.uploadTitle}</h2>
        <p className="text-sm text-slate-400 mt-1">{tr.uploadSubtitle}</p>
      </div>

      {/* Recessed 3D Dropzone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        onClick={() => !uploading && inputRef.current?.click()}
        className={`card-3d-inset cursor-pointer rounded-3xl border-2 border-dashed p-12 text-center transition duration-200 ${
          dragging
            ? "border-emerald-400 bg-emerald-500/10 shadow-[inset_0_0_40px_rgba(16,185,129,0.22),0_0_32px_rgba(16,185,129,0.25)] scale-[1.01]"
            : "border-slate-700/80 hover:border-emerald-400/55"
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void processFile(f);
            e.target.value = "";
          }}
        />
        <div className="animate-float-slow mx-auto mb-5 h-16 w-16 rounded-2xl bg-gradient-to-br from-emerald-500/25 via-slate-900 to-sky-500/20 border border-emerald-400/45 shadow-[0_14px_30px_-10px_rgba(16,185,129,0.5),inset_0_1px_0_rgba(255,255,255,0.3)] flex items-center justify-center text-emerald-200 font-extrabold text-sm tracking-wider">
          PDF
        </div>
        <p className="text-base font-semibold text-slate-100">
          {uploading ? tr.uploading : tr.dropzoneHint}
        </p>
        <p className="text-xs text-slate-400 mt-1.5">{tr.dropzoneSub}</p>
        {selectedName && (
          <div
            className="inline-block mt-4 rounded-xl border border-white/10 bg-slate-900/90 px-3.5 py-1.5 text-xs text-emerald-300 font-mono"
            dir="ltr"
          >
            {selectedName}
          </div>
        )}
      </div>

      {/* 5-Stage 3D Pipeline Stepper */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        {steps.map((label, idx) => {
          const active = uploading;
          const done = result !== null;
          return (
            <div
              key={label}
              className={`card-3d rounded-2xl px-3.5 py-3 text-xs transition ${
                done
                  ? "border-emerald-400/45 text-emerald-200 shadow-[0_0_20px_-8px_rgba(16,185,129,0.5)]"
                  : active
                    ? "border-sky-400/50 text-sky-200 animate-pulse"
                    : "text-slate-400"
              }`}
            >
              <div className="flex items-center justify-between mb-1">
                <span className="font-mono text-[10px] opacity-75">0{idx + 1}</span>
                {done && <span className="text-emerald-300 text-xs font-bold">✓</span>}
              </div>
              <div className="font-semibold leading-snug">{label}</div>
            </div>
          );
        })}
      </div>

      {error && (
        <div className="card-3d rounded-2xl border-rose-400/45 bg-rose-500/10 px-4 py-3.5 text-sm text-rose-200">
          {error}
        </div>
      )}

      {result && (
        <TiltCard3D maxTilt={2.5} className={`card-3d rounded-3xl p-6 space-y-4 ${verdictAccent(result.verdict)}`}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-[11px] font-mono uppercase tracking-widest opacity-85">
                {result.verdict}
              </div>
              <div className="text-xl font-bold text-white mt-0.5">
                {tr.stateLabel}: <span className="font-mono">{result.state}</span>
                {result.document_id !== null && (
                  <span className="ms-2 text-sm font-mono opacity-80">
                    (#{result.document_id})
                  </span>
                )}
              </div>
            </div>
            <div className="flex items-center gap-2">
              {result.state === "POSTED" && (
                <button
                  type="button"
                  onClick={onOpenLedger}
                  className="btn-3d btn-3d-emerald rounded-xl px-4 py-2 text-xs"
                >
                  {tr.inspectLedger}
                </button>
              )}
              {result.document_id !== null && result.state === "EXCEPTION_REVIEW" && (
                <button
                  type="button"
                  onClick={() => onOpenReviewDoc(result.document_id!)}
                  className="btn-3d btn-3d-amber rounded-xl px-4 py-2 text-xs"
                >
                  {tr.openInReview}
                </button>
              )}
            </div>
          </div>

          <div className="flex flex-wrap gap-4 text-xs opacity-90">
            <div className="rounded-lg bg-slate-950/60 border border-white/10 px-2.5 py-1">
              {tr.correlationId}: <span className="font-mono text-white">{result.correlation_id}</span>
            </div>
            {result.journal_entry_number && (
              <div className="rounded-lg bg-slate-950/60 border border-white/10 px-2.5 py-1">
                {tr.journalEntry}:{" "}
                <span className="font-mono font-bold text-emerald-300">
                  {result.journal_entry_number}
                </span>
              </div>
            )}
            {result.duplicate_of_document_id && (
              <div className="rounded-lg bg-slate-950/60 border border-white/10 px-2.5 py-1">
                {tr.duplicateOf}
                <span className="font-mono font-bold text-rose-300">
                  {result.duplicate_of_document_id}
                </span>
              </div>
            )}
          </div>

          {result.discrepancies.length > 0 && (
            <div className="space-y-2 pt-3 border-t border-white/10">
              <div className="text-xs font-bold text-slate-100">
                {tr.discrepancies} ({result.discrepancies.length})
              </div>
              <div className="space-y-2">
                {result.discrepancies.map((d, i) => (
                  <div
                    key={`${d.code}-${i}`}
                    className="card-3d-inset rounded-xl px-3.5 py-2.5 text-xs text-slate-200"
                  >
                    <div className="flex items-center gap-2 mb-1">
                      <span className="rounded-md px-2 py-0.5 font-mono text-[11px] font-bold bg-rose-500/20 border border-rose-400/30 text-rose-200">
                        {d.code}
                      </span>
                      {d.field_name && (
                        <span className="font-mono text-slate-400">{d.field_name}</span>
                      )}
                    </div>
                    <div>{d.message}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </TiltCard3D>
      )}
    </div>
  );
}
