import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { t } from "../i18n";
import type { DocumentDetail, ExceptionSummary, Lang, User } from "../types";

interface Props {
  lang: Lang;
  token: string;
  user: User;
  initialDocId: number | null;
  onConsumeDeepLink: () => void;
  onQueueChanged: () => void;
}

const REJECT_CODES = [
  "BANK_MISMATCH",
  "PRICE_OVERCHARGE",
  "QTY_DISCREPANCY",
  "INVALID_VENDOR",
  "MATH_OR_TAX_ERROR",
  "SUSPECTED_FRAUD",
  "MISSING_GRN",
  "OTHER",
];

export function ReviewQueueView({
  lang,
  token,
  user,
  initialDocId,
  onConsumeDeepLink,
  onQueueChanged,
}: Props) {
  const tr = t(lang);
  const [filterState, setFilterState] = useState<string>(() =>
    initialDocId ? "ALL" : "EXCEPTION_REVIEW"
  );
  const [items, setItems] = useState<ExceptionSummary[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(initialDocId);
  const [detail, setDetail] = useState<DocumentDetail | null>(null);
  const [pdfUrl, setPdfUrl] = useState<string | null>(null);
  const [showRawOcr, setShowRawOcr] = useState(false);

  const [loadingList, setLoadingList] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Decision inputs
  const [approveReason, setApproveReason] = useState("");
  const [rejectCode, setRejectCode] = useState("BANK_MISMATCH");
  const [rejectNotes, setRejectNotes] = useState("");
  const [releaseReason, setReleaseReason] = useState("");

  const keyFields: ReadonlyArray<{ key: string; label: string }> = [
    { key: "supplier_name", label: tr.fieldSupplier },
    { key: "supplier_tax_id", label: tr.fieldTaxId },
    { key: "invoice_number", label: tr.fieldInvoiceNo },
    { key: "invoice_date", label: tr.fieldInvoiceDate },
    { key: "po_number", label: tr.fieldPoNo },
    { key: "iban", label: tr.fieldIban },
    { key: "currency", label: tr.fieldCurrency },
    { key: "net", label: tr.fieldNet },
    { key: "vat_amount", label: tr.fieldVat },
    { key: "total", label: tr.fieldTotal },
  ];

  async function loadList(stateOverride?: string) {
    setLoadingList(true);
    try {
      const data = await api.listExceptions(token, stateOverride ?? filterState);
      setItems(data);

      if (initialDocId && data.some((d) => d.id === initialDocId)) {
        setSelectedId(initialDocId);
        onConsumeDeepLink();
      } else {
        setSelectedId((prev) => {
          if (prev !== null && data.some((d) => d.id === prev)) {
            return prev;
          }
          return data[0]?.id ?? null;
        });
      }
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : tr.loadingList);
    } finally {
      setLoadingList(false);
    }
  }

  useEffect(() => {
    void loadList(filterState);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filterState, token]);

  useEffect(() => {
    if (initialDocId) {
      setFilterState("ALL");
      setSelectedId(initialDocId);
    }
  }, [initialDocId]);

  useEffect(() => {
    let active = true;
    let createdUrl: string | null = null;

    async function loadDetail(docId: number) {
      setLoadingDetail(true);
      setActionErr(null);
      setActionMsg(null);
      setDetail(null);
      setPdfUrl(null);
      try {
        const [d, url] = await Promise.all([
          api.getDocument(token, docId),
          api.fetchDocumentPdfUrl(token, docId).catch(() => null),
        ]);
        if (!active) {
          if (url) URL.revokeObjectURL(url);
          return;
        }
        createdUrl = url;
        setDetail(d);
        setPdfUrl(url);
      } catch (err) {
        if (active) {
          setActionErr(err instanceof ApiError ? err.message : tr.loadingDoc);
        }
      } finally {
        if (active) setLoadingDetail(false);
      }
    }

    if (selectedId !== null) {
      void loadDetail(selectedId);
    } else {
      setDetail(null);
      setPdfUrl(null);
    }
    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [selectedId, token, tr.loadingDoc]);

  async function handleApprove() {
    if (!detail) return;
    setActionErr(null);
    setActionMsg(null);
    setSubmitting(true);
    try {
      const res = await api.decideException(token, detail.id, {
        decision: "APPROVED",
        reason_code: "MANUAL_OVERRIDE",
        reason_text: approveReason,
      });
      setApproveReason("");
      setActionMsg(
        `${tr.approvedPostedMsg}${res.journal_entry_number ? ` (${res.journal_entry_number})` : ""}${res.n8n_resumed ? ` — ${tr.n8nResumed}` : ""}`
      );
      const refreshed = await api.getDocument(token, detail.id);
      setDetail(refreshed);
      await loadList();
      onQueueChanged();
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : "Approval failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleReject() {
    if (!detail) return;
    setActionErr(null);
    setActionMsg(null);
    setSubmitting(true);
    try {
      const res = await api.decideException(token, detail.id, {
        decision: "REJECTED",
        reason_code: rejectCode,
        reason_text: rejectNotes || undefined,
      });
      setRejectNotes("");
      setActionMsg(
        `${tr.rejectedMsg} (${rejectCode})${res.n8n_resumed ? ` — ${tr.n8nResumed}` : ""}`
      );
      const refreshed = await api.getDocument(token, detail.id);
      setDetail(refreshed);
      await loadList();
      onQueueChanged();
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : "Rejection failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleReleaseNumber() {
    if (!detail) return;
    setActionErr(null);
    setActionMsg(null);
    setSubmitting(true);
    try {
      await api.releaseInvoiceNumber(token, detail.id, releaseReason);
      setReleaseReason("");
      setActionMsg(tr.numberAlreadyReleased);
      const refreshed = await api.getDocument(token, detail.id);
      setDetail(refreshed);
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : "Release failed");
    } finally {
      setSubmitting(false);
    }
  }

  const readerA = detail?.extractions.find((e) => e.reader === "READER_A");
  const readerB = detail?.extractions.find((e) => e.reader === "READER_B");
  const disagreedMap = new Map(
    (detail?.discrepancies ?? [])
      .filter((d) => d.code === "READER_DISAGREE" && d.field_name)
      .map((d) => [d.field_name!, d])
  );
  const missingSet = new Set(
    (detail?.discrepancies ?? [])
      .filter((d) => d.code === "FIELD_MISSING" && d.field_name)
      .map((d) => d.field_name!)
  );

  const stateBadge = (st: string) => {
    switch (st) {
      case "POSTED":
      case "AUTO_APPROVED":
        return "bg-emerald-500/15 text-emerald-300 border-emerald-400/35";
      case "EXCEPTION_REVIEW":
        return "bg-amber-500/15 text-amber-300 border-amber-400/35";
      case "REJECTED":
      case "REJECTED_DUPLICATE":
      case "FAILED":
        return "bg-rose-500/15 text-rose-300 border-rose-400/35";
      default:
        return "bg-slate-700/60 text-slate-300 border-slate-600";
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      {/* Left Queue Sidebar */}
      <div className="lg:col-span-3 space-y-3">
        <h2 className="text-lg font-bold tracking-tight text-white">{tr.queueTitle}</h2>
        <div className="grid grid-cols-2 gap-1.5">
          {[
            ["EXCEPTION_REVIEW", tr.filterPending],
            ["REJECTED", tr.filterRejected],
            ["POSTED", tr.filterPosted],
            ["ALL", tr.filterAll],
          ].map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setFilterState(key)}
              className={`rounded-xl px-2.5 py-2 text-xs font-semibold border transition ${
                filterState === key
                  ? "border-emerald-400/50 bg-emerald-500/15 text-emerald-200 shadow-[inset_0_1px_0_rgba(255,255,255,0.18),0_4px_14px_-6px_rgba(16,185,129,0.5)]"
                  : "border-white/10 bg-slate-900/70 text-slate-400 hover:text-slate-100"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="space-y-2.5 max-h-[70vh] overflow-y-auto pe-1">
          {loadingList ? (
            <div className="card-3d rounded-2xl text-xs text-slate-400 p-4 text-center">
              {tr.loadingList}
            </div>
          ) : items.length === 0 ? (
            <div className="card-3d rounded-2xl p-5 text-xs text-slate-400 text-center">
              {tr.emptyQueue}
            </div>
          ) : (
            items.map((item) => {
              const selected = selectedId === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setSelectedId(item.id)}
                  className={`w-full text-start rounded-2xl p-3.5 transition space-y-1.5 ${
                    selected
                      ? "card-3d border-emerald-400/60 shadow-[0_0_24px_-8px_rgba(16,185,129,0.55)]"
                      : "card-3d card-3d-hover opacity-90 hover:opacity-100"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-mono text-slate-400">#{item.id}</span>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${stateBadge(item.state)}`}
                    >
                      {item.state}
                    </span>
                  </div>
                  <div className="text-xs font-semibold text-slate-100 truncate" dir="ltr">
                    {item.filename}
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span dir="ltr" className="font-mono text-slate-300">
                      {item.total_amount ? `${item.total_amount} ${item.currency ?? ""}` : "—"}
                    </span>
                    <span className="uppercase font-mono text-[10px]">
                      {item.language} · {item.input_type === "SCANNED_PDF" ? "SCAN" : "PDF"}
                    </span>
                  </div>
                  {item.discrepancies.length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-1">
                      {item.discrepancies.slice(0, 3).map((d, i) => (
                        <span
                          key={`${d.code}-${i}`}
                          className="rounded-md bg-rose-500/15 border border-rose-400/25 px-1.5 py-0.5 text-[10px] font-mono text-rose-300"
                        >
                          {d.code}
                        </span>
                      ))}
                    </div>
                  )}
                </button>
              );
            })
          )}
        </div>
      </div>

      {/* Center + Right Split Workspace (NO 3D transform on iframe ancestor!) */}
      <div className="lg:col-span-9">
        {loadingDetail ? (
          <div className="card-3d rounded-3xl p-12 text-sm text-slate-400 text-center">
            {tr.loadingDoc}
          </div>
        ) : !detail ? (
          <div className="card-3d rounded-3xl p-12 text-sm text-slate-400 text-center">
            {tr.selectDocument}
          </div>
        ) : (
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
            {/* PDF Viewer Pane */}
            <div className="xl:col-span-6 rounded-3xl border border-white/10 bg-[#0b1222] shadow-[0_24px_50px_-20px_rgba(0,0,0,0.85)] overflow-hidden flex flex-col min-h-[680px]">
              <div className="flex items-center justify-between px-4 py-3 border-b border-white/10 bg-slate-900/90">
                <div className="min-w-0">
                  <div className="text-xs font-bold text-slate-100">{tr.pdfPreview}</div>
                  <div className="text-[11px] text-slate-400 font-mono truncate" dir="ltr">
                    {detail.filename} ({detail.page_count}p · {detail.input_type})
                  </div>
                </div>
                {pdfUrl && (
                  <a
                    href={pdfUrl}
                    download={detail.filename}
                    className="btn-3d btn-3d-slate rounded-xl px-3 py-1.5 text-xs shrink-0"
                  >
                    {tr.downloadPdf}
                  </a>
                )}
              </div>
              {pdfUrl ? (
                <iframe
                  title={detail.filename}
                  src={pdfUrl}
                  className="w-full flex-1 bg-white min-h-[620px]"
                />
              ) : (
                <div className="flex-1 flex items-center justify-center text-xs text-slate-400 p-6">
                  {tr.pdfUnavailable}
                </div>
              )}
            </div>

            {/* Right Inspector + Discrepancies + Decision Pane */}
            <div className="xl:col-span-6 space-y-4">
              {/* Header Meta */}
              <div className="card-3d rounded-2xl p-4 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="text-sm font-bold text-white">
                    {tr.documentLabel} #{detail.id}
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-xs font-bold ${stateBadge(detail.state)}`}
                  >
                    {detail.state}
                  </span>
                </div>
                <div className="text-[11px] text-slate-400 font-mono break-all" dir="ltr">
                  SHA-256: {detail.sha256.slice(0, 24)}... · Corr: {detail.correlation_id}
                </div>
                {(readerA || readerB) && (
                  <div className="flex flex-wrap gap-2 pt-1 text-[10px] font-mono">
                    {readerA && (
                      <span className="rounded-md border border-sky-400/25 bg-sky-500/10 px-2 py-0.5 text-sky-200">
                        A: {readerA.engine_name} · {readerA.duration_ms}ms
                      </span>
                    )}
                    {readerB && (
                      <span className="rounded-md border border-emerald-400/25 bg-emerald-500/10 px-2 py-0.5 text-emerald-200">
                        B: {readerB.engine_name} · {readerB.duration_ms}ms
                      </span>
                    )}
                  </div>
                )}
              </div>

              {actionMsg && (
                <div className="card-3d rounded-2xl border-emerald-400/45 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-200">
                  {actionMsg}
                </div>
              )}
              {actionErr && (
                <div className="card-3d rounded-2xl border-rose-400/45 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
                  {actionErr}
                </div>
              )}

              {/* Discrepancy Chips */}
              <div className="card-3d rounded-2xl p-4 space-y-2.5">
                <div className="text-xs font-bold text-slate-100">
                  {tr.discrepancies} ({detail.discrepancies.length})
                </div>
                {detail.discrepancies.length === 0 ? (
                  <div className="text-xs text-emerald-300">{tr.noDiscrepancies}</div>
                ) : (
                  <div className="space-y-2">
                    {detail.discrepancies.map((d, idx) => (
                      <div
                        key={`${d.code}-${idx}`}
                        className="rounded-xl border border-rose-400/35 bg-rose-500/10 p-3 text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-bold text-rose-200">{d.code}</span>
                          {d.field_name && (
                            <span className="font-mono text-[11px] text-slate-300">
                              {d.field_name}
                            </span>
                          )}
                        </div>
                        <div className="text-slate-100">{d.message}</div>
                        {(d.expected_value || d.actual_value) && (
                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 pt-1 text-[11px] font-mono">
                            <div className="rounded-lg bg-slate-950/60 px-2 py-1 text-emerald-300 break-all">
                              {tr.expected}: {d.expected_value ?? "—"}
                            </div>
                            <div className="rounded-lg bg-slate-950/60 px-2 py-1 text-amber-300 break-all">
                              {tr.actual}: {d.actual_value ?? "—"}
                            </div>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Dual-Reader Field Comparison */}
              <div className="card-3d rounded-2xl p-4 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="text-xs font-bold text-slate-100">
                    {tr.dualReadersTitle}
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowRawOcr((v) => !v)}
                    className="text-[11px] font-medium text-sky-300 hover:underline"
                  >
                    {tr.showRawOcr}
                  </button>
                </div>

                {!readerA && !readerB ? (
                  <div className="card-3d-inset rounded-xl p-4 text-xs text-slate-400">
                    {tr.noExtractions}
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="border-b border-white/10 text-slate-400">
                          <th className="py-1.5 text-start font-medium">{tr.field}</th>
                          <th className="py-1.5 text-start font-medium">{tr.readerA}</th>
                          <th className="py-1.5 text-start font-medium">{tr.readerB}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/5">
                        {keyFields.map(({ key, label }) => {
                          const rawVal = readerA?.parsed_json
                            ? (readerA.parsed_json as Record<string, unknown>)[key]
                            : undefined;
                          const valStr =
                            rawVal !== undefined && rawVal !== null && rawVal !== ""
                              ? String(rawVal)
                              : "—";
                          const disag = disagreedMap.get(key);
                          const isMiss = missingSet.has(key);
                          const canCorroborate = Boolean(readerA && readerB && valStr !== "—");
                          return (
                            <tr
                              key={key}
                              className={disag || isMiss ? "bg-amber-500/10" : undefined}
                            >
                              <td className="py-2 text-start text-slate-400 whitespace-nowrap pe-3">
                                {label}
                              </td>
                              <td className="py-2 text-start pe-3">
                                <span
                                  dir={key === "supplier_name" ? "auto" : "ltr"}
                                  className="inline-block font-mono text-slate-100 break-all"
                                >
                                  {valStr}
                                </span>
                              </td>
                              <td className="py-2 text-start">
                                {isMiss ? (
                                  <span className="rounded-md bg-rose-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-rose-200">
                                    {tr.missing}
                                  </span>
                                ) : disag ? (
                                  <div className="space-y-0.5">
                                    <span className="rounded-md bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-200">
                                      {tr.mismatch}
                                    </span>
                                    {disag.actual_value && (
                                      <div className="text-[10px] font-mono text-amber-200/80 break-all">
                                        <span dir="ltr" className="inline-block">
                                          {disag.actual_value}
                                        </span>
                                      </div>
                                    )}
                                  </div>
                                ) : canCorroborate ? (
                                  <span className="rounded-md bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                                    {tr.corroborated}
                                  </span>
                                ) : (
                                  <span className="rounded-md bg-slate-700/50 px-1.5 py-0.5 text-[10px] font-semibold text-slate-300">
                                    {tr.notAvailable}
                                  </span>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}

                {showRawOcr && readerB?.raw_text && (
                  <pre className="card-3d-inset max-h-40 overflow-auto rounded-xl p-3 text-[11px] text-slate-300 whitespace-pre-wrap">
                    {readerB.raw_text}
                  </pre>
                )}

                {readerA?.parsed_json?.lines && readerA.parsed_json.lines.length > 0 && (
                  <div className="pt-2 border-t border-white/10">
                    <div className="text-[11px] font-bold text-slate-300 mb-1.5">
                      {tr.lineItems}
                    </div>
                    <div className="space-y-1.5">
                      {readerA.parsed_json.lines.map((ln, idx) => (
                        <div
                          key={idx}
                          className="card-3d-inset flex items-center justify-between text-[11px] rounded-xl px-3 py-2"
                        >
                          <span className="text-slate-200 truncate pe-2">
                            {ln.item_code ? `[${ln.item_code}] ` : ""}
                            {ln.description ?? "—"}
                          </span>
                          <span className="font-mono text-slate-300 shrink-0" dir="ltr">
                            {ln.quantity ?? "?"} × {ln.unit_price ?? "?"} = {ln.line_total ?? "?"}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Human Decision Controls (EXCEPTION_REVIEW) */}
              {detail.state === "EXCEPTION_REVIEW" && (
                <div className="card-3d rounded-2xl p-4 space-y-4">
                  <div className="text-xs font-bold text-white">{tr.decisionPanel}</div>

                  {/* Approve Box */}
                  <div className="space-y-2 rounded-2xl border border-emerald-400/25 bg-emerald-500/5 p-3.5">
                    <label className="block text-[11px] text-emerald-200 font-semibold">
                      {tr.writtenReasonLabel}
                    </label>
                    <textarea
                      rows={2}
                      value={approveReason}
                      onChange={(e) => setApproveReason(e.target.value)}
                      placeholder={tr.writtenReasonPlaceholder}
                      className="card-3d-inset w-full rounded-xl px-3 py-2 text-xs text-slate-100 focus:border-emerald-400 focus:outline-none"
                    />
                    <button
                      type="button"
                      disabled={submitting || !approveReason.trim()}
                      onClick={() => void handleApprove()}
                      className="btn-3d btn-3d-emerald w-full rounded-xl px-3 py-2.5 text-xs"
                    >
                      {tr.approveBtn}
                    </button>
                  </div>

                  {/* Reject Box */}
                  <div className="space-y-2 rounded-2xl border border-rose-400/25 bg-rose-500/5 p-3.5">
                    <label className="block text-[11px] text-rose-200 font-semibold">
                      {tr.rejectCodeLabel}
                    </label>
                    <select
                      value={rejectCode}
                      onChange={(e) => setRejectCode(e.target.value)}
                      className="card-3d-inset w-full rounded-xl px-3 py-2 text-xs text-slate-100"
                    >
                      {REJECT_CODES.map((c) => (
                        <option key={c} value={c} className="bg-slate-950">
                          {c}
                        </option>
                      ))}
                    </select>
                    <input
                      type="text"
                      value={rejectNotes}
                      onChange={(e) => setRejectNotes(e.target.value)}
                      placeholder={tr.rejectNotesLabel}
                      className="card-3d-inset w-full rounded-xl px-3 py-2 text-xs text-slate-100"
                    />
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleReject()}
                      className="btn-3d btn-3d-rose w-full rounded-xl px-3 py-2.5 text-xs"
                    >
                      {tr.rejectBtn}
                    </button>
                  </div>
                </div>
              )}

              {/* Admin-Only Release Invoice Number (REJECTED) */}
              {detail.state === "REJECTED" && (
                <div className="card-3d rounded-2xl p-4 space-y-2.5">
                  <div className="text-xs font-bold text-amber-200">
                    {tr.releaseNumberTitle}
                  </div>
                  {detail.number_released ? (
                    <div className="text-xs text-emerald-300">{tr.numberAlreadyReleased}</div>
                  ) : user.role !== "admin" ? (
                    <div className="text-xs text-slate-400">{tr.reviewerReleaseLocked}</div>
                  ) : (
                    <>
                      <p className="text-[11px] text-slate-400">{tr.releaseNumberHint}</p>
                      <input
                        type="text"
                        value={releaseReason}
                        onChange={(e) => setReleaseReason(e.target.value)}
                        placeholder={tr.releaseReasonPlaceholder}
                        className="card-3d-inset w-full rounded-xl px-3 py-2 text-xs text-slate-100"
                      />
                      <button
                        type="button"
                        disabled={submitting || !releaseReason.trim()}
                        onClick={() => void handleReleaseNumber()}
                        className="btn-3d btn-3d-amber rounded-xl px-3.5 py-2 text-xs"
                      >
                        {tr.releaseNumberBtn}
                      </button>
                    </>
                  )}
                </div>
              )}

              {/* Decision History */}
              {detail.decisions.length > 0 && (
                <div className="card-3d rounded-2xl p-4 space-y-2">
                  <div className="text-xs font-bold text-slate-100">
                    {tr.decisionHistory}
                  </div>
                  {detail.decisions.map((dec) => (
                    <div
                      key={dec.id}
                      className="card-3d-inset rounded-xl px-3 py-2.5 text-xs"
                    >
                      <div className="flex justify-between gap-2">
                        <span className="font-bold text-slate-100">{dec.decision}</span>
                        <span className="text-[11px] text-slate-400 font-mono">
                          {dec.reason_code ?? "—"}
                        </span>
                      </div>
                      {dec.reason_text && (
                        <div className="text-slate-300 mt-1">{dec.reason_text}</div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
