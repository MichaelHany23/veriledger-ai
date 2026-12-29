import {
  ArrowCounterClockwiseIcon,
  CaretDownIcon,
  CheckCircleIcon,
  CircleNotchIcon,
  DownloadSimpleIcon,
  FilePdfIcon,
  KeyReturnIcon,
  LockSimpleIcon,
  ProhibitIcon,
  WarningCircleIcon,
  XCircleIcon,
} from "@phosphor-icons/react";
import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { t } from "../i18n";
import type { DocumentDetail, ExceptionSummary, Lang, User } from "../types";
import {
  explainDiscrepancyWithAction,
  formatDateShort,
  friendlyRejectReason,
} from "../utils/plainCopy";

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
  const [selectedFieldKey, setSelectedFieldKey] = useState<string | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [showRawOcr, setShowRawOcr] = useState(false);

  const [loadingList, setLoadingList] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Pinned decision bar mode ("approve" | "reject" | null)
  const [decisionDrawer, setDecisionDrawer] = useState<"approve" | "reject" | null>(null);
  const [approveReason, setApproveReason] = useState("");
  const [rejectCode, setRejectCode] = useState("BANK_MISMATCH");
  const [rejectNotes, setRejectNotes] = useState("");
  const [releaseReason, setReleaseReason] = useState("");

  const keyFields: ReadonlyArray<{ key: string; label: string; numeric?: boolean }> = [
    { key: "supplier_name", label: tr.fieldSupplier },
    { key: "supplier_tax_id", label: tr.fieldTaxId, numeric: true },
    { key: "invoice_number", label: tr.fieldInvoiceNo, numeric: true },
    { key: "invoice_date", label: tr.fieldInvoiceDate, numeric: true },
    { key: "po_number", label: tr.fieldPoNo, numeric: true },
    { key: "iban", label: tr.fieldIban, numeric: true },
    { key: "currency", label: tr.fieldCurrency },
    { key: "net", label: tr.fieldNet, numeric: true },
    { key: "vat_amount", label: tr.fieldVat, numeric: true },
    { key: "total", label: tr.fieldTotal, numeric: true },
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
      setDecisionDrawer(null);
      setSelectedFieldKey(null);
      setDetailsOpen(false);
      setShowRawOcr(false);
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
    if (!detail || !approveReason.trim()) return;
    setActionErr(null);
    setActionMsg(null);
    setSubmitting(true);
    try {
      const res = await api.decideException(token, detail.id, {
        decision: "APPROVED",
        reason_code: "MANUAL_OVERRIDE",
        reason_text: approveReason.trim(),
      });
      setApproveReason("");
      setDecisionDrawer(null);
      setActionMsg(
        `${tr.approvedPostedMsg}${res.journal_entry_number ? ` — ${res.journal_entry_number}` : ""}${res.n8n_resumed ? ` · ${tr.n8nResumed}` : ""}`
      );
      if (filterState === "EXCEPTION_REVIEW") {
        // Animate the approved row out of the queue immediately
        setItems((prev) => prev.filter((item) => item.id !== detail.id));
      }
      const refreshed = await api.getDocument(token, detail.id);
      setDetail(refreshed);
      await loadList();
      onQueueChanged();
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : "Could not approve this invoice.");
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
        reason_text: rejectNotes.trim() || undefined,
      });
      setRejectNotes("");
      setDecisionDrawer(null);
      setActionMsg(
        `${tr.rejectedMsg} — ${friendlyRejectReason(rejectCode, lang)}${res.n8n_resumed ? ` · ${tr.n8nResumed}` : ""}`
      );
      if (filterState === "EXCEPTION_REVIEW") {
        setItems((prev) => prev.filter((item) => item.id !== detail.id));
      }
      const refreshed = await api.getDocument(token, detail.id);
      setDetail(refreshed);
      await loadList();
      onQueueChanged();
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : "Could not reject this invoice.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleReleaseNumber() {
    if (!detail || !releaseReason.trim()) return;
    setActionErr(null);
    setActionMsg(null);
    setSubmitting(true);
    try {
      await api.releaseInvoiceNumber(token, detail.id, releaseReason.trim());
      setReleaseReason("");
      setActionMsg(tr.numberAlreadyReleased);
      const refreshed = await api.getDocument(token, detail.id);
      setDetail(refreshed);
    } catch (err) {
      setActionErr(err instanceof ApiError ? err.message : "Could not release this invoice number.");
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

  function renderStateChip(st: string) {
    if (st === "POSTED" || st === "AUTO_APPROVED") {
      return (
        <span
          className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--green-soft)", color: "var(--green)" }}
        >
          <CheckCircleIcon size={14} weight="fill" />
          <span>{tr.statusPosted}</span>
        </span>
      );
    }
    if (st === "EXCEPTION_REVIEW") {
      return (
        <span
          className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--yellow)", color: "var(--ink)" }}
        >
          <WarningCircleIcon size={14} weight="bold" />
          <span>{tr.statusNeedsLook}</span>
        </span>
      );
    }
    if (st === "REJECTED_DUPLICATE") {
      return (
        <span
          className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--red-soft)", color: "var(--red)" }}
        >
          <ProhibitIcon size={14} weight="bold" />
          <span>{tr.statusDuplicate}</span>
        </span>
      );
    }
    return (
      <span
        className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[13px] font-semibold"
        style={{ backgroundColor: "var(--red-soft)", color: "var(--red)" }}
      >
        <XCircleIcon size={14} weight="fill" />
        <span>{tr.statusRejected}</span>
      </span>
    );
  }

  // Highlight matching text in OCR snippet if user clicked a field
  const selectedFieldVal =
    selectedFieldKey && readerA?.parsed_json
      ? (readerA.parsed_json as Record<string, unknown>)[selectedFieldKey]
      : null;

  return (
    <div className="space-y-6">
      {/* Page Header + Filter Bar */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="font-heading font-bold text-2xl sm:text-[28px] tracking-tight" style={{ color: "var(--ink)" }}>
            {tr.queueTitle}
          </h1>
          <p className="text-[15px]" style={{ color: "var(--ink-muted)" }}>
            {lang === "ar"
              ? "قارن الفاتورة الأصلية مع البيانات المستخرجة، ثم اعتمدها أو ارفضها."
              : "Check the PDF alongside the extracted fields, then approve or reject."}
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Invoice status filter"
          className="inline-flex flex-wrap items-center gap-1.5 p-1 rounded-xl border"
          style={{
            backgroundColor: "var(--surface)",
            borderColor: "var(--border)",
          }}
        >
          {(
            [
              ["EXCEPTION_REVIEW", tr.filterPending],
              ["POSTED", tr.filterPosted],
              ["REJECTED", tr.filterRejected],
              ["ALL", tr.filterAll],
            ] as const
          ).map(([key, label]) => {
            const active = filterState === key;
            return (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setFilterState(key)}
                className="rounded-lg px-3.5 py-1.5 text-[14px] font-semibold transition-colors cursor-pointer"
                style={
                  active
                    ? {
                        backgroundColor: "var(--cobalt)",
                        color: "#FFFFFF",
                      }
                    : {
                        color: "var(--ink-muted)",
                      }
                }
              >
                {label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Main Split: Compact Queue List + Side-by-Side PDF & Inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Queue List Column */}
        <section
          aria-label={tr.queueTitle}
          className="lg:col-span-3 desk-surface rounded-xl overflow-hidden"
        >
          <div className="max-h-[72vh] overflow-y-auto divide-y" style={{ borderColor: "var(--border)" }}>
            {loadingList ? (
              <div className="p-6 text-[15px] flex items-center gap-2" style={{ color: "var(--ink-muted)" }}>
                <CircleNotchIcon size={18} className="animate-spin" color="var(--cobalt)" />
                <span>{tr.loadingList}</span>
              </div>
            ) : items.length === 0 ? (
              <div className="p-6 text-center space-y-2">
                <CheckCircleIcon
                  size={28}
                  weight="duotone"
                  color="var(--green)"
                  className="mx-auto"
                />
                <div className="font-heading font-semibold text-[15px]" style={{ color: "var(--ink)" }}>
                  {tr.emptyQueue}
                </div>
                <p className="text-[14px]" style={{ color: "var(--ink-muted)" }}>
                  {lang === "ar"
                    ? "جرّب تبديل الفلتر أعلاه أو ارفع فاتورة جديدة."
                    : "Try switching the filter above or upload a new invoice."}
                </p>
              </div>
            ) : (
              <AnimatePresence initial={false}>
                {items.map((item) => {
                  const selected = selectedId === item.id;
                  return (
                    <motion.button
                      key={item.id}
                      layout
                      initial={{ opacity: 0, height: 0 }}
                      animate={{ opacity: 1, height: "auto" }}
                      exit={{ opacity: 0, x: lang === "ar" ? 28 : -28, height: 0 }}
                      transition={{ duration: 0.2, ease: "easeOut" }}
                      type="button"
                      onClick={() => setSelectedId(item.id)}
                      className="w-full text-start p-3.5 block transition-colors cursor-pointer border-s-4"
                      style={{
                        backgroundColor: selected ? "var(--cobalt-soft)" : "var(--surface)",
                        borderInlineStartColor: selected ? "var(--cobalt)" : "transparent",
                        borderBottomColor: "var(--border)",
                      }}
                    >
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <span
                          className="font-heading font-semibold text-[14px] truncate"
                          style={{ color: "var(--ink)" }}
                        >
                          <span dir="ltr" className="inline-block">
                            {item.normalized_invoice_number || item.filename}
                          </span>
                        </span>
                        {renderStateChip(item.state)}
                      </div>

                      <div className="flex items-center justify-between gap-2 text-[14px] tabular-nums">
                        <span className="font-medium" style={{ color: "var(--ink)" }}>
                          {item.total_amount ? (
                            <span dir="ltr" className="inline-block">
                              {item.total_amount} {item.currency ?? ""}
                            </span>
                          ) : (
                            "—"
                          )}
                        </span>
                        <span className="text-[13px]" style={{ color: "var(--ink-subtle)" }}>
                          {formatDateShort(item.invoice_date || item.created_at, lang)}
                        </span>
                      </div>

                      {item.discrepancies.length > 0 && (
                        <div className="mt-1.5 text-[13px]" style={{ color: "var(--ink-muted)" }}>
                          {item.discrepancies.length}{" "}
                          {lang === "ar"
                            ? item.discrepancies.length === 1
                              ? "ملاحظة"
                              : "ملاحظات"
                            : item.discrepancies.length === 1
                              ? "check needs a look"
                              : "checks need a look"}
                        </div>
                      )}
                    </motion.button>
                  );
                })}
              </AnimatePresence>
            )}
          </div>
        </section>

        {/* Right Side-by-Side Detail Workspace */}
        <section className="lg:col-span-9 space-y-4">
          {actionMsg && (
            <div
              role="status"
              className="rounded-xl border px-4 py-3 text-[15px] flex items-center gap-2.5"
              style={{
                backgroundColor: "var(--green-soft)",
                borderColor: "var(--green-border)",
                color: "var(--ink)",
              }}
            >
              <CheckCircleIcon size={20} weight="fill" color="var(--green)" className="shrink-0" />
              <span>{actionMsg}</span>
            </div>
          )}

          {actionErr && (
            <div
              role="alert"
              className="rounded-xl border px-4 py-3 text-[15px] flex items-center justify-between gap-3"
              style={{
                backgroundColor: "var(--red-soft)",
                borderColor: "var(--red-border)",
                color: "var(--ink)",
              }}
            >
              <div className="flex items-center gap-2.5">
                <XCircleIcon size={20} weight="fill" color="var(--red)" className="shrink-0" />
                <span>{actionErr}</span>
              </div>
              <button
                type="button"
                onClick={() => void loadList()}
                className="inline-flex items-center gap-1 text-[14px] font-semibold cursor-pointer"
                style={{ color: "var(--red)" }}
              >
                <ArrowCounterClockwiseIcon size={15} />
                <span>{tr.recentRetry}</span>
              </button>
            </div>
          )}

          {loadingDetail ? (
            <div className="desk-surface rounded-xl p-12 text-center text-[15px] flex items-center justify-center gap-2.5" style={{ color: "var(--ink-muted)" }}>
              <CircleNotchIcon size={20} className="animate-spin" color="var(--cobalt)" />
              <span>{tr.loadingDoc}</span>
            </div>
          ) : !detail ? (
            <div className="desk-surface rounded-xl p-12 text-center text-[15px]" style={{ color: "var(--ink-muted)" }}>
              {tr.selectDocument}
            </div>
          ) : (
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
              {/* Side 1: Original PDF Paper Sheet */}
              <div className="xl:col-span-6 desk-surface rounded-xl overflow-hidden flex flex-col min-h-[640px] xl:sticky xl:top-4">
                <div
                  className="flex items-center justify-between gap-3 px-4 py-3 border-b"
                  style={{
                    backgroundColor: "var(--surface-subtle)",
                    borderColor: "var(--border)",
                  }}
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <FilePdfIcon size={20} weight="duotone" color="var(--cobalt)" className="shrink-0" />
                    <div className="min-w-0">
                      <div className="font-heading font-semibold text-[14px]" style={{ color: "var(--ink)" }}>
                        {tr.pdfPreview}
                      </div>
                      <div className="text-[13px] truncate" style={{ color: "var(--ink-muted)" }}>
                        <span dir="ltr" className="inline-block">
                          {detail.filename}
                        </span>
                      </div>
                    </div>
                  </div>
                  {pdfUrl && (
                    <a
                      href={pdfUrl}
                      download={detail.filename}
                      className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[14px] font-semibold shrink-0"
                      style={{
                        backgroundColor: "var(--surface)",
                        borderColor: "var(--border-strong)",
                        color: "var(--ink)",
                      }}
                    >
                      <DownloadSimpleIcon size={16} />
                      <span>{tr.downloadPdf}</span>
                    </a>
                  )}
                </div>

                {pdfUrl ? (
                  <iframe
                    title={detail.filename}
                    src={pdfUrl}
                    className="w-full flex-1 bg-white min-h-[580px]"
                  />
                ) : (
                  <div className="flex-1 flex items-center justify-center p-8 text-[15px]" style={{ color: "var(--ink-muted)" }}>
                    {tr.pdfUnavailable}
                  </div>
                )}
              </div>

              {/* Side 2: Failed Checks First -> Extracted Fields -> Pinned Approve/Reject */}
              <div className="xl:col-span-6 space-y-4 pb-4">
                {/* Summary Header */}
                <div className="desk-surface rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="font-heading font-bold text-[17px]" style={{ color: "var(--ink)" }}>
                      {tr.documentLabel} #{detail.id}
                    </div>
                    <div className="text-[14px] tabular-nums" style={{ color: "var(--ink-muted)" }}>
                      {detail.total_amount ? (
                        <span dir="ltr" className="inline-block font-semibold" style={{ color: "var(--ink)" }}>
                          {detail.total_amount} {detail.currency ?? ""}
                        </span>
                      ) : null}
                      {detail.total_amount ? " · " : ""}
                      {formatDateShort(detail.invoice_date || detail.created_at, lang)}
                    </div>
                  </div>
                  {renderStateChip(detail.state)}
                </div>

                {/* 1. FAILED CHECKS FIRST (what is wrong + what to do) */}
                <div className="desk-surface rounded-xl p-4 sm:p-5 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="font-heading font-semibold text-[16px]" style={{ color: "var(--ink)" }}>
                      {tr.discrepancies}
                    </h2>
                    {detail.discrepancies.length > 0 && (
                      <span
                        className="tabular-nums rounded-md px-2 py-0.5 text-[13px] font-semibold"
                        style={{ backgroundColor: "var(--yellow)", color: "var(--ink)" }}
                      >
                        {detail.discrepancies.length}
                      </span>
                    )}
                  </div>

                  {detail.discrepancies.length === 0 ? (
                    <div
                      className="rounded-lg px-3.5 py-2.5 text-[15px] flex items-center gap-2"
                      style={{ backgroundColor: "var(--green-soft)", color: "var(--green)" }}
                    >
                      <CheckCircleIcon size={18} weight="fill" />
                      <span>{tr.noDiscrepancies}</span>
                    </div>
                  ) : (
                    <ul className="space-y-2.5">
                      {detail.discrepancies.map((d, idx) => {
                        const guide = explainDiscrepancyWithAction(d, lang);
                        const isSevere = d.severity === "REJECT";
                        return (
                          <li
                            key={`${d.code}-${idx}`}
                            className="rounded-xl border p-3.5 space-y-2"
                            style={
                              isSevere
                                ? {
                                    backgroundColor: "var(--red-soft)",
                                    borderColor: "var(--red-border)",
                                  }
                                : {
                                    backgroundColor: "var(--yellow-soft)",
                                    borderColor: "var(--yellow-border)",
                                  }
                            }
                          >
                            <div className="flex items-start gap-2.5">
                              {isSevere ? (
                                <XCircleIcon
                                  size={19}
                                  weight="fill"
                                  color="var(--red)"
                                  className="mt-0.5 shrink-0"
                                />
                              ) : (
                                <WarningCircleIcon
                                  size={19}
                                  weight="fill"
                                  color="var(--ink)"
                                  className="mt-0.5 shrink-0"
                                />
                              )}
                              <div className="space-y-1 min-w-0">
                                <div className="font-semibold text-[15px]" style={{ color: "var(--ink)" }}>
                                  {guide.whatWrong}
                                </div>
                                <div className="text-[14px]" style={{ color: "var(--ink-muted)" }}>
                                  {guide.whatToDo}
                                </div>
                              </div>
                            </div>

                            {(d.expected_value || d.actual_value) && (
                              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1 text-[14px] tabular-nums">
                                <div
                                  className="rounded-lg border px-3 py-1.5"
                                  style={{
                                    backgroundColor: "var(--surface)",
                                    borderColor: "var(--border)",
                                  }}
                                >
                                  <span className="text-[13px] block" style={{ color: "var(--ink-subtle)" }}>
                                    {tr.expected}
                                  </span>
                                  <span dir="ltr" className="inline-block font-semibold break-all" style={{ color: "var(--green)" }}>
                                    {d.expected_value ?? "—"}
                                  </span>
                                </div>
                                <div
                                  className="rounded-lg border px-3 py-1.5"
                                  style={{
                                    backgroundColor: "var(--surface)",
                                    borderColor: "var(--border)",
                                  }}
                                >
                                  <span className="text-[13px] block" style={{ color: "var(--ink-subtle)" }}>
                                    {tr.actual}
                                  </span>
                                  <span dir="ltr" className="inline-block font-semibold break-all" style={{ color: "var(--red)" }}>
                                    {d.actual_value ?? "—"}
                                  </span>
                                </div>
                              </div>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>

                {/* 2. EXTRACTED FIELDS */}
                <div className="desk-surface rounded-xl overflow-hidden">
                  <div
                    className="px-4 py-3 border-b flex items-center justify-between gap-2"
                    style={{
                      backgroundColor: "var(--surface-subtle)",
                      borderColor: "var(--border)",
                    }}
                  >
                    <h2 className="font-heading font-semibold text-[16px]" style={{ color: "var(--ink)" }}>
                      {tr.dualReadersTitle}
                    </h2>
                    <span className="text-[13px]" style={{ color: "var(--ink-muted)" }}>
                      {lang === "ar" ? "انقر على أي حقل لتمييزه" : "Click a field to focus"}
                    </span>
                  </div>

                  {!readerA && !readerB ? (
                    <div className="p-5 text-[15px]" style={{ color: "var(--ink-muted)" }}>
                      {tr.noExtractions}
                    </div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-[15px] border-collapse">
                        <thead>
                          <tr
                            className="border-b text-[13px] font-heading font-semibold"
                            style={{
                              borderColor: "var(--border)",
                              color: "var(--ink-muted)",
                            }}
                          >
                            <th className="py-2.5 px-4 text-start">{tr.field}</th>
                            <th className="py-2.5 px-4 text-start">{tr.readerA}</th>
                            <th className="py-2.5 px-4 text-end">{tr.readerB}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                          {keyFields.map(({ key, label, numeric }) => {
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
                            const isFocused = selectedFieldKey === key;

                            return (
                              <tr
                                key={key}
                                onClick={() =>
                                  setSelectedFieldKey((cur) => (cur === key ? null : key))
                                }
                                className="cursor-pointer transition-colors"
                                style={{
                                  backgroundColor: isFocused
                                    ? "var(--yellow)"
                                    : disag || isMiss
                                      ? "var(--yellow-soft)"
                                      : "var(--surface)",
                                  borderColor: "var(--border)",
                                }}
                              >
                                <td className="py-2.5 px-4 font-medium whitespace-nowrap" style={{ color: "var(--ink-muted)" }}>
                                  {label}
                                </td>
                                <td className={`py-2.5 px-4 ${numeric ? "tabular-nums" : ""}`} style={{ color: "var(--ink)" }}>
                                  <span
                                    dir={key === "supplier_name" ? "auto" : "ltr"}
                                    className="inline-block font-medium break-all"
                                  >
                                    {valStr}
                                  </span>
                                </td>
                                <td className="py-2.5 px-4 text-end whitespace-nowrap">
                                  {isMiss ? (
                                    <span
                                      className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[13px] font-semibold"
                                      style={{ backgroundColor: "var(--red-soft)", color: "var(--red)" }}
                                    >
                                      <XCircleIcon size={14} weight="fill" />
                                      <span>{tr.missing}</span>
                                    </span>
                                  ) : disag ? (
                                    <span
                                      className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[13px] font-semibold"
                                      style={{ backgroundColor: "var(--yellow)", color: "var(--ink)" }}
                                    >
                                      <WarningCircleIcon size={14} weight="bold" />
                                      <span>{tr.mismatch}</span>
                                    </span>
                                  ) : canCorroborate ? (
                                    <span
                                      className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[13px] font-semibold"
                                      style={{ backgroundColor: "var(--green-soft)", color: "var(--green)" }}
                                    >
                                      <CheckCircleIcon size={14} weight="fill" />
                                      <span>{tr.corroborated}</span>
                                    </span>
                                  ) : (
                                    <span className="text-[13px]" style={{ color: "var(--ink-subtle)" }}>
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

                  {selectedFieldKey && (
                    <div
                      className="px-4 py-2.5 border-t text-[14px] flex items-center justify-between gap-2"
                      style={{
                        backgroundColor: "var(--yellow-soft)",
                        borderColor: "var(--yellow-border)",
                        color: "var(--ink)",
                      }}
                    >
                      <span>
                        {lang === "ar"
                          ? `الحقل المحدد: ${selectedFieldVal ?? "—"} (مواضع النص على PDF غير متوفرة من الخادم حالياً)`
                          : `Focused value: ${selectedFieldVal ?? "—"} (PDF coordinates aren't returned by the server for box highlighting)`}
                      </span>
                    </div>
                  )}

                  {/* Line Items */}
                  {readerA?.parsed_json?.lines && readerA.parsed_json.lines.length > 0 && (
                    <div className="p-4 border-t space-y-2" style={{ borderColor: "var(--border)" }}>
                      <h3 className="font-heading font-semibold text-[14px]" style={{ color: "var(--ink)" }}>
                        {tr.lineItems}
                      </h3>
                      <div className="divide-y rounded-lg border" style={{ borderColor: "var(--border)" }}>
                        {readerA.parsed_json.lines.map((ln, idx) => (
                          <div
                            key={idx}
                            className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-[14px]"
                            style={{ borderColor: "var(--border)" }}
                          >
                            <span style={{ color: "var(--ink)" }}>
                              {ln.item_code ? `${ln.item_code} · ` : ""}
                              {ln.description ?? "—"}
                            </span>
                            <span className="tabular-nums font-semibold" style={{ color: "var(--ink-muted)" }} dir="ltr">
                              {ln.quantity ?? "?"} × {ln.unit_price ?? "?"} = {ln.line_total ?? "?"}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {/* 3. ADMIN-ONLY RELEASE NUMBER (when REJECTED) */}
                {detail.state === "REJECTED" && (
                  <div className="desk-surface rounded-xl p-4 space-y-3">
                    <div className="flex items-center gap-2 font-heading font-semibold text-[15px]" style={{ color: "var(--ink)" }}>
                      <KeyReturnIcon size={18} color="var(--cobalt)" />
                      <span>{tr.releaseNumberTitle}</span>
                    </div>
                    {detail.number_released ? (
                      <div className="text-[15px] flex items-center gap-2" style={{ color: "var(--green)" }}>
                        <CheckCircleIcon size={18} weight="fill" />
                        <span>{tr.numberAlreadyReleased}</span>
                      </div>
                    ) : user.role !== "admin" ? (
                      <div className="text-[14px] flex items-center gap-2" style={{ color: "var(--ink-muted)" }}>
                        <LockSimpleIcon size={16} />
                        <span>{tr.reviewerReleaseLocked}</span>
                      </div>
                    ) : (
                      <div className="space-y-2.5">
                        <p className="text-[14px]" style={{ color: "var(--ink-muted)" }}>
                          {tr.releaseNumberHint}
                        </p>
                        <div className="flex flex-wrap gap-2">
                          <input
                            type="text"
                            value={releaseReason}
                            onChange={(e) => setReleaseReason(e.target.value)}
                            placeholder={tr.releaseReasonPlaceholder}
                            className="flex-1 min-w-[200px] rounded-lg border px-3 py-2 text-[15px]"
                            style={{
                              borderColor: "var(--border-strong)",
                              backgroundColor: "var(--surface)",
                              color: "var(--ink)",
                            }}
                          />
                          <button
                            type="button"
                            disabled={submitting || !releaseReason.trim()}
                            onClick={() => void handleReleaseNumber()}
                            className="rounded-lg px-4 py-2 text-[15px] font-semibold cursor-pointer disabled:opacity-45"
                            style={{ backgroundColor: "var(--cobalt)", color: "#FFFFFF" }}
                          >
                            {tr.releaseNumberBtn}
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* 4. DECISION HISTORY */}
                {detail.decisions.length > 0 && (
                  <div className="desk-surface rounded-xl p-4 space-y-2.5">
                    <h3 className="font-heading font-semibold text-[15px]" style={{ color: "var(--ink)" }}>
                      {tr.decisionHistory}
                    </h3>
                    <ul className="divide-y" style={{ borderColor: "var(--border)" }}>
                      {detail.decisions.map((dec) => (
                        <li key={dec.id} className="py-2.5 space-y-1 text-[14px]" style={{ borderColor: "var(--border)" }}>
                          <div className="flex items-center justify-between gap-2">
                            <span
                              className="font-semibold"
                              style={{
                                color: dec.decision === "APPROVED" ? "var(--green)" : "var(--red)",
                              }}
                            >
                              {dec.decision === "APPROVED" ? tr.approvedPostedMsg : tr.rejectedMsg}
                            </span>
                            {dec.reason_code && (
                              <span style={{ color: "var(--ink-muted)" }}>
                                {friendlyRejectReason(dec.reason_code, lang)}
                              </span>
                            )}
                          </div>
                          {dec.reason_text && (
                            <p style={{ color: "var(--ink)" }}>{dec.reason_text}</p>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* 5. EXPANDABLE TECHNICAL DETAILS */}
                <div className="desk-surface rounded-xl p-4">
                  <button
                    type="button"
                    onClick={() => setDetailsOpen((o) => !o)}
                    aria-expanded={detailsOpen}
                    className="inline-flex items-center gap-1.5 text-[14px] font-medium cursor-pointer"
                    style={{ color: "var(--ink-muted)" }}
                  >
                    <CaretDownIcon
                      size={16}
                      className={`transition-transform duration-150 ${detailsOpen ? "rotate-180" : ""}`}
                    />
                    <span>{tr.detailsToggle}</span>
                  </button>

                  <AnimatePresence>
                    {detailsOpen && (
                      <motion.div
                        initial={{ opacity: 0, height: 0 }}
                        animate={{ opacity: 1, height: "auto" }}
                        exit={{ opacity: 0, height: 0 }}
                        transition={{ duration: 0.18, ease: "easeOut" }}
                        className="overflow-hidden"
                      >
                        <div className="mt-3 pt-3 border-t space-y-2.5 text-[14px]" style={{ borderColor: "var(--border)" }}>
                          <div className="flex flex-wrap justify-between gap-2">
                            <span style={{ color: "var(--ink-muted)" }}>{tr.correlationId}</span>
                            <span dir="ltr" style={{ color: "var(--ink)" }}>{detail.correlation_id}</span>
                          </div>
                          <div className="flex flex-wrap justify-between gap-2">
                            <span style={{ color: "var(--ink-muted)" }}>
                              {lang === "ar" ? "بصمة الملف" : "File fingerprint"}
                            </span>
                            <span dir="ltr" style={{ color: "var(--ink)" }}>{detail.sha256.slice(0, 24)}…</span>
                          </div>
                          {readerA && (
                            <div className="flex flex-wrap justify-between gap-2">
                              <span style={{ color: "var(--ink-muted)" }}>{tr.readerA}</span>
                              <span dir="ltr" className="tabular-nums" style={{ color: "var(--ink)" }}>
                                {readerA.engine_name} · {readerA.duration_ms} ms
                              </span>
                            </div>
                          )}
                          {readerB && (
                            <div className="flex flex-wrap justify-between gap-2">
                              <span style={{ color: "var(--ink-muted)" }}>{tr.readerB}</span>
                              <span dir="ltr" className="tabular-nums" style={{ color: "var(--ink)" }}>
                                {readerB.engine_name} · {readerB.duration_ms} ms
                              </span>
                            </div>
                          )}
                          {readerB?.raw_text && (
                            <div className="pt-1">
                              <button
                                type="button"
                                onClick={() => setShowRawOcr((v) => !v)}
                                className="text-[14px] font-medium underline cursor-pointer"
                                style={{ color: "var(--cobalt)" }}
                              >
                                {tr.showRawOcr}
                              </button>
                              {showRawOcr && (
                                <pre
                                  className="mt-2 max-h-44 overflow-auto rounded-lg border p-3 text-[13px] whitespace-pre-wrap"
                                  style={{
                                    backgroundColor: "var(--surface-subtle)",
                                    borderColor: "var(--border)",
                                    color: "var(--ink)",
                                  }}
                                >
                                  {readerB.raw_text}
                                </pre>
                              )}
                            </div>
                          )}
                        </div>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </div>

                {/* 6. PINNED APPROVE & REJECT BAR (always visible while reviewing) */}
                {detail.state === "EXCEPTION_REVIEW" && (
                  <div
                    className="sticky bottom-16 md:bottom-4 z-20 rounded-xl border p-4 space-y-3"
                    style={{
                      backgroundColor: "var(--surface)",
                      borderColor: "var(--border-strong)",
                      boxShadow: "var(--shadow-popover)",
                    }}
                  >
                    <div className="flex flex-wrap items-center gap-2.5">
                      <button
                        type="button"
                        onClick={() =>
                          setDecisionDrawer((d) => (d === "approve" ? null : "approve"))
                        }
                        className="flex-1 min-w-[140px] inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-[15px] font-semibold text-white cursor-pointer"
                        style={{ backgroundColor: "var(--green)" }}
                      >
                        <CheckCircleIcon size={19} weight="bold" />
                        <span>{tr.approveBtn}</span>
                      </button>

                      <button
                        type="button"
                        onClick={() =>
                          setDecisionDrawer((d) => (d === "reject" ? null : "reject"))
                        }
                        className="flex-1 min-w-[140px] inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-[15px] font-semibold border cursor-pointer"
                        style={{
                          backgroundColor:
                            decisionDrawer === "reject" ? "var(--red)" : "var(--red-soft)",
                          borderColor: "var(--red-border)",
                          color: decisionDrawer === "reject" ? "#FFFFFF" : "var(--red)",
                        }}
                      >
                        <XCircleIcon size={19} weight="bold" />
                        <span>{tr.rejectBtn}</span>
                      </button>
                    </div>

                    <AnimatePresence>
                      {decisionDrawer === "approve" && (
                        <motion.div
                          key="approve-drawer"
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: "auto" }}
                          exit={{ opacity: 0, height: 0 }}
                          transition={{ duration: 0.18, ease: "easeOut" }}
                          className="overflow-hidden"
                        >
                          <div className="pt-2 border-t space-y-2.5" style={{ borderColor: "var(--border)" }}>
                            <label className="block text-[14px] font-semibold" style={{ color: "var(--ink)" }}>
                              {tr.writtenReasonLabel}
                            </label>
                            <textarea
                              rows={2}
                              value={approveReason}
                              onChange={(e) => setApproveReason(e.target.value)}
                              placeholder={tr.writtenReasonPlaceholder}
                              className="w-full rounded-lg border px-3 py-2 text-[15px]"
                              style={{
                                borderColor: "var(--border-strong)",
                                backgroundColor: "var(--surface)",
                                color: "var(--ink)",
                              }}
                            />
                            <div className="flex justify-end gap-2">
                              <button
                                type="button"
                                onClick={() => setDecisionDrawer(null)}
                                className="rounded-lg border px-3.5 py-2 text-[14px] font-medium cursor-pointer"
                                style={{
                                  borderColor: "var(--border-strong)",
                                  color: "var(--ink-muted)",
                                }}
                              >
                                {tr.cancel}
                              </button>
                              <button
                                type="button"
                                disabled={submitting || !approveReason.trim()}
                                onClick={() => void handleApprove()}
                                className="inline-flex items-center gap-2 rounded-lg px-4 py-2 text-[15px] font-semibold text-white cursor-pointer disabled:opacity-45"
                                style={{ backgroundColor: "var(--green)" }}
                              >
                                {submitting && <CircleNotchIcon size={16} className="animate-spin" />}
                                <span>{tr.approveBtn}</span>
                              </button>
                            </div>
                          </div>
                        </motion.div>
                      )}

                      {decisionDrawer === "reject" && (
                        <motion.div
                          key="reject-drawer"
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: "auto" }}
                          exit={{ opacity: 0, height: 0 }}
                          transition={{ duration: 0.18, ease: "easeOut" }}
                          className="overflow-hidden"
                        >
                          <div className="pt-2 border-t space-y-2.5" style={{ borderColor: "var(--border)" }}>
                            <label className="block text-[14px] font-semibold" style={{ color: "var(--ink)" }}>
                              {tr.rejectCodeLabel}
                            </label>
                            <select
                              value={rejectCode}
                              onChange={(e) => setRejectCode(e.target.value)}
                              className="w-full rounded-lg border px-3 py-2 text-[15px]"
                              style={{
                                borderColor: "var(--border-strong)",
                                backgroundColor: "var(--surface)",
                                color: "var(--ink)",
                              }}
                            >
                              {REJECT_CODES.map((c) => (
                                <option key={c} value={c}>
                                  {friendlyRejectReason(c, lang)}
                                </option>
                              ))}
                            </select>
                            <input
                              type="text"
                              value={rejectNotes}
                              onChange={(e) => setRejectNotes(e.target.value)}
                              placeholder={tr.rejectNotesLabel}
                              className="w-full rounded-lg border px-3 py-2 text-[15px]"
                              style={{
                                borderColor: "var(--border-strong)",
                                backgroundColor: "var(--surface)",
                                color: "var(--ink)",
                              }}
                            />
                            <div className="flex justify-end gap-2">
                              <button
                                type="button"
                                onClick={() => setDecisionDrawer(null)}
                                className="rounded-lg border px-3.5 py-2 text-[14px] font-medium cursor-pointer"
                                style={{
                                  borderColor: "var(--border-strong)",
                                  color: "var(--ink-muted)",
                                }}
                              >
                                {tr.cancel}
                              </button>
                              <button
                                type="button"
                                disabled={submitting}
                                onClick={() => void handleReject()}
                                className="inline-flex items-center gap-2 rounded-lg px-4 py-2 text-[15px] font-semibold text-white cursor-pointer disabled:opacity-45"
                                style={{ backgroundColor: "var(--red)" }}
                              >
                                {submitting && <CircleNotchIcon size={16} className="animate-spin" />}
                                <span>{tr.rejectBtn}</span>
                              </button>
                            </div>
                          </div>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
