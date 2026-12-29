import {
  ArrowCounterClockwiseIcon,
  ArrowRightIcon,
  CaretDownIcon,
  CheckCircleIcon,
  CircleDashedIcon,
  CircleNotchIcon,
  FilePdfIcon,
  ProhibitIcon,
  TrayArrowDownIcon,
  WarningCircleIcon,
  XCircleIcon,
} from "@phosphor-icons/react";
import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { api, ApiError } from "../api";
import { t } from "../i18n";
import type { Discrepancy, ExceptionSummary, IngestResponse, Lang } from "../types";

interface Props {
  lang: Lang;
  token: string;
  onOpenReviewDoc: (docId: number) => void;
  onOpenLedger: () => void;
  onOpenHistory: () => void;
  onIngestComplete: () => void;
}

type StageState = "waiting" | "active" | "done" | "flagged" | "failed" | "skipped";

const READING_CODES = new Set(["READER_DISAGREE", "FIELD_MISSING", "DEGRADED_SCAN", "HIDDEN_TEXT"]);
const MATCHING_CODES = new Set([
  "PO_MISSING",
  "PO_EXPIRED",
  "GRN_MISSING",
  "QTY_OVER",
  "PRICE_OVER",
  "SPLIT_INVOICE",
]);

function computeStageStates(uploading: boolean, result: IngestResponse | null): StageState[] {
  // Never mark any stage as done before the backend actually responds.
  if (uploading) {
    return ["active", "waiting", "waiting", "waiting"];
  }
  if (!result) {
    return ["waiting", "waiting", "waiting", "waiting"];
  }

  const codes = new Set(result.discrepancies.map((d) => d.code));
  if (result.verdict === "REJECTED_DUPLICATE" || result.state === "REJECTED_DUPLICATE") {
    return ["failed", "skipped", "skipped", "failed"];
  }

  const readingFlag = [...codes].some((c) => READING_CODES.has(c));
  const matchingFlag = [...codes].some((c) => MATCHING_CODES.has(c));
  const rulesFlag = [...codes].some((c) => !READING_CODES.has(c) && !MATCHING_CODES.has(c));

  const finalState: StageState =
    result.state === "POSTED" || result.verdict === "AUTO_APPROVED" ? "done" : "flagged";

  return [
    readingFlag ? "flagged" : "done",
    rulesFlag ? "flagged" : "done",
    matchingFlag ? "flagged" : "done",
    finalState,
  ];
}

function friendlyFieldName(fieldName: string | null | undefined, lang: Lang): string | null {
  if (!fieldName) return null;
  const en: Record<string, string> = {
    supplier_name: "Supplier",
    supplier_tax_id: "Tax ID",
    invoice_number: "Invoice number",
    invoice_date: "Invoice date",
    due_date: "Due date",
    po_number: "Purchase order",
    iban: "Bank account (IBAN)",
    currency: "Currency",
    net: "Subtotal",
    vat_amount: "VAT",
    total: "Total",
  };
  const ar: Record<string, string> = {
    supplier_name: "اسم المورد",
    supplier_tax_id: "الرقم الضريبي",
    invoice_number: "رقم الفاتورة",
    invoice_date: "تاريخ الفاتورة",
    due_date: "تاريخ الاستحقاق",
    po_number: "رقم أمر الشراء",
    iban: "رقم الآيبان",
    currency: "العملة",
    net: "الصافي",
    vat_amount: "الضريبة",
    total: "الإجمالي",
  };
  return (lang === "ar" ? ar : en)[fieldName] || null;
}

function explainDiscrepancy(d: Discrepancy, lang: Lang): string {
  const fieldLabel = friendlyFieldName(d.field_name, lang);
  if (d.code === "READER_DISAGREE" && fieldLabel) {
    return lang === "ar"
      ? `اختلف القارئان في قراءة «${fieldLabel}» — يرجى التأكد من القيمة على الفاتورة.`
      : `The two readers disagreed on ${fieldLabel} — check the value on the PDF.`;
  }
  if (d.code === "FIELD_MISSING" && fieldLabel) {
    return lang === "ar"
      ? `حقل «${fieldLabel}» غير موجود أو غير واضح على الفاتورة.`
      : `${fieldLabel} is missing or unreadable on the invoice.`;
  }

  const mapEn: Record<string, string> = {
    BANK_CHANGED: "The bank account (IBAN) on this invoice does not match the supplier record.",
    VENDOR_UNKNOWN: "This supplier is not in the approved vendor directory.",
    VENDOR_BLOCKED: "This supplier account is blocked or pending approval.",
    MATH_ERROR: "The subtotal, VAT, and total do not add up.",
    VAT_MISMATCH: "The VAT amount does not match the country rate for these items.",
    CAP_EXCEEDED: "The invoice total is above the auto-approval limit and needs sign-off.",
    PRICE_OVER: "A line price is higher than the purchase order price.",
    QTY_OVER: "The billed quantity is higher than what was ordered or received.",
    GRN_MISSING: "No goods receipt has been recorded for this order yet.",
    PO_MISSING: "We could not find a matching purchase order.",
    PO_EXPIRED: "The referenced purchase order has expired.",
    READER_DISAGREE: "The two invoice readers disagreed on one or more values.",
    FIELD_MISSING: "A required invoice field is missing or unreadable.",
    DUP_FILE: "This exact PDF file was already uploaded earlier.",
    DUP_NUMBER: "This invoice number was already submitted for this supplier.",
    DUP_NEAR: "This looks very similar to another recent invoice from the same supplier.",
    SPLIT_INVOICE: "Combined invoices against this order exceed the received quantity.",
  };

  const mapAr: Record<string, string> = {
    BANK_CHANGED: "رقم الحساب البنكي (الآيبان) في الفاتورة لا يطابق المسجّل للمورد.",
    VENDOR_UNKNOWN: "هذا المورد غير مسجّل في دليل الموردين المعتمدين.",
    VENDOR_BLOCKED: "حساب هذا المورد موقوف أو بانتظار التفعيل.",
    MATH_ERROR: "الصافي والضريبة والإجمالي لا يتطابقون حسابياً.",
    VAT_MISMATCH: "قيمة الضريبة لا تطابق النسبة المقررة لهذه البنود.",
    CAP_EXCEEDED: "إجمالي الفاتورة يتجاوز حد الترحيل التلقائي ويحتاج موافقة.",
    PRICE_OVER: "سعر أحد البنود أعلى من السعر المتفق عليه في أمر الشراء.",
    QTY_OVER: "الكمية المفوترة أكبر من الكمية المطلوبة أو المستلمة.",
    GRN_MISSING: "لا يوجد سند استلام مسجّل لأمر الشراء هذا حتى الآن.",
    PO_MISSING: "لم نعثر على أمر شراء مطابق لهذه الفاتورة.",
    PO_EXPIRED: "انتهت صلاحية أمر الشراء المذكور في الفاتورة.",
    READER_DISAGREE: "اختلف القارئان في قراءة حقل واحد أو أكثر من الفاتورة.",
    FIELD_MISSING: "أحد الحقول الأساسية في الفاتورة ناقص أو غير واضح.",
    DUP_FILE: "تم رفع ملف PDF هذا بعينه من قبل.",
    DUP_NUMBER: "رقم الفاتورة هذا مسجّل مسبقاً لنفس المورد.",
    DUP_NEAR: "هذه الفاتورة تشبه فاتورة أخرى حديثة لنفس المورد.",
    SPLIT_INVOICE: "مجموع الفواتير على أمر الشراء يتجاوز الكمية المستلمة.",
  };

  const table = lang === "ar" ? mapAr : mapEn;
  return table[d.code] || d.message;
}

function formatDateShort(iso: string | null | undefined, lang: Lang): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-EG" : "en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(dt);
}

export function UploadView({
  lang,
  token,
  onOpenReviewDoc,
  onOpenLedger,
  onOpenHistory,
  onIngestComplete,
}: Props) {
  const tr = t(lang);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [selectedName, setSelectedName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<IngestResponse | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);

  // Recent invoices list (real data from /api/v1/exceptions?state=ALL)
  const [recent, setRecent] = useState<ExceptionSummary[]>([]);
  const [recentLoading, setRecentLoading] = useState(true);
  const [recentError, setRecentError] = useState<string | null>(null);

  const loadRecent = useCallback(async () => {
    setRecentLoading(true);
    setRecentError(null);
    try {
      const rows = await api.listExceptions(token, "ALL");
      setRecent(rows.slice(0, 8));
    } catch (err) {
      setRecentError(err instanceof ApiError ? err.message : tr.recentError);
    } finally {
      setRecentLoading(false);
    }
  }, [token, tr.recentError]);

  useEffect(() => {
    void loadRecent();
  }, [loadRecent]);

  async function processFile(file: File) {
    setError(null);
    setResult(null);
    setDetailsOpen(false);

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
      void loadRecent();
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

  function resetSheet() {
    setSelectedName(null);
    setResult(null);
    setError(null);
    setDetailsOpen(false);
  }

  const stageStates = computeStageStates(uploading, result);
  const stages = [
    {
      title: tr.stageReading,
      hint: uploading ? tr.stageReadingActive : tr.stageReadingHint,
      state: stageStates[0],
    },
    {
      title: tr.stageRules,
      hint: stageStates[1] === "skipped" ? tr.stageSkippedDuplicate : tr.stageRulesHint,
      state: stageStates[1],
    },
    {
      title: tr.stageMatching,
      hint: stageStates[2] === "skipped" ? tr.stageSkippedDuplicate : tr.stageMatchingHint,
      state: stageStates[2],
    },
    {
      title: tr.stageResult,
      hint:
        result === null
          ? tr.stageWaiting
          : result.state === "POSTED" || result.verdict === "AUTO_APPROVED"
            ? tr.stampPosted
            : result.state === "REJECTED_DUPLICATE" || result.verdict === "REJECTED_DUPLICATE"
              ? tr.stampDuplicate
              : tr.stampNeedsLook,
      state: stageStates[3],
    },
  ];

  const isPosted = result?.state === "POSTED" || result?.verdict === "AUTO_APPROVED";
  const isDuplicate =
    result?.state === "REJECTED_DUPLICATE" || result?.verdict === "REJECTED_DUPLICATE";

  const showActiveSheet = uploading || result !== null;

  function renderStageIcon(st: StageState) {
    if (st === "active") {
      return (
        <CircleNotchIcon
          size={20}
          weight="bold"
          color="var(--cobalt)"
          className="animate-spin shrink-0"
        />
      );
    }
    if (st === "done") {
      return <CheckCircleIcon size={20} weight="fill" color="var(--green)" className="shrink-0" />;
    }
    if (st === "flagged") {
      return (
        <span
          className="inline-flex items-center justify-center h-5 w-5 rounded shrink-0"
          style={{ backgroundColor: "var(--yellow)", color: "var(--ink)" }}
        >
          <WarningCircleIcon size={16} weight="bold" />
        </span>
      );
    }
    if (st === "failed") {
      return <XCircleIcon size={20} weight="fill" color="var(--red)" className="shrink-0" />;
    }
    return <CircleDashedIcon size={20} color="var(--border-strong)" className="shrink-0" />;
  }

  function renderStatusBadge(doc: ExceptionSummary) {
    if (doc.state === "POSTED") {
      return (
        <span
          className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--green-soft)", color: "var(--green)" }}
        >
          <CheckCircleIcon size={15} weight="fill" />
          <span>{tr.statusPosted}</span>
        </span>
      );
    }
    if (doc.state === "EXCEPTION_REVIEW") {
      return (
        <span
          className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--yellow)", color: "var(--ink)" }}
        >
          <WarningCircleIcon size={15} weight="bold" />
          <span>{tr.statusNeedsLook}</span>
        </span>
      );
    }
    if (doc.state === "REJECTED_DUPLICATE") {
      return (
        <span
          className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--red-soft)", color: "var(--red)" }}
        >
          <ProhibitIcon size={15} weight="bold" />
          <span>{tr.statusDuplicate}</span>
        </span>
      );
    }
    if (doc.state === "REJECTED") {
      return (
        <span
          className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--red-soft)", color: "var(--red)" }}
        >
          <XCircleIcon size={15} weight="fill" />
          <span>{tr.statusRejected}</span>
        </span>
      );
    }
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[13px] font-semibold"
        style={{ backgroundColor: "var(--yellow-soft)", color: "var(--ink)" }}
      >
        <WarningCircleIcon size={15} weight="bold" />
        <span>{tr.statusFailed}</span>
      </span>
    );
  }

  return (
    <div className="space-y-8">
      {/* Page Heading */}
      <header className="space-y-1.5">
        <h1 className="font-heading font-bold text-2xl sm:text-[28px] tracking-tight" style={{ color: "var(--ink)" }}>
          {tr.uploadTitle}
        </h1>
        <p className="text-[15px] max-w-2xl" style={{ color: "var(--ink-muted)" }}>
          {tr.uploadSubtitle}
        </p>
      </header>

      {/* Main Paper-Tray Drop Zone & Active Processing Sheet */}
      <section aria-label={tr.uploadTitle}>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          className="sr-only"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void processFile(f);
            e.target.value = "";
          }}
        />

        {/* Outer Paper Tray Shell */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!uploading) setDragging(true);
          }}
          onDragLeave={(e) => {
            if (e.currentTarget === e.target) setDragging(false);
          }}
          onDrop={handleDrop}
          className="desk-surface rounded-2xl p-3 sm:p-4"
        >
          {/* Tray Well — opens slightly on dragover */}
          <motion.div
            animate={
              dragging
                ? { scaleY: 1.02, y: -3 }
                : { scaleY: 1, y: 0 }
            }
            transition={{ duration: 0.18, ease: "easeOut" }}
            data-dragging={dragging ? "true" : "false"}
            className="desk-tray-well rounded-xl p-5 sm:p-8 transition-colors"
          >
            <AnimatePresence mode="wait">
              {!showActiveSheet ? (
                <motion.div
                  key="empty-tray"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0, y: 8 }}
                  transition={{ duration: 0.18, ease: "easeOut" }}
                  className="flex flex-col items-center text-center py-6 sm:py-9 gap-4"
                >
                  <motion.div
                    animate={dragging ? { y: -6, scale: 1.06 } : { y: 0, scale: 1 }}
                    transition={{ duration: 0.18, ease: "easeOut" }}
                    className="h-14 w-14 rounded-xl flex items-center justify-center border"
                    style={{
                      backgroundColor: dragging ? "var(--cobalt)" : "var(--surface)",
                      borderColor: dragging ? "var(--cobalt)" : "var(--border-strong)",
                      color: dragging ? "#FFFFFF" : "var(--cobalt)",
                      boxShadow: "var(--shadow-paper)",
                    }}
                  >
                    <TrayArrowDownIcon size={28} weight="duotone" />
                  </motion.div>

                  <div className="space-y-1">
                    <h2 className="font-heading font-semibold text-lg sm:text-xl" style={{ color: "var(--ink)" }}>
                      {dragging ? tr.trayDragging : tr.trayPrompt}
                    </h2>
                    <p className="text-[15px]" style={{ color: "var(--ink-muted)" }}>
                      {tr.traySub}
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={() => inputRef.current?.click()}
                    className="inline-flex items-center gap-2 rounded-lg px-5 py-2.5 text-[15px] font-semibold text-white transition-colors cursor-pointer"
                    style={{ backgroundColor: "var(--cobalt)" }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.backgroundColor = "var(--cobalt-hover)";
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.backgroundColor = "var(--cobalt)";
                    }}
                  >
                    <FilePdfIcon size={19} weight="bold" />
                    <span>{tr.trayButton}</span>
                  </button>
                </motion.div>
              ) : (
                /* Active Invoice Paper Sheet sliding into the tray */
                <motion.div
                  key={selectedName || "sheet"}
                  initial={{ opacity: 0, y: -26 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: 12 }}
                  transition={{ duration: 0.24, ease: "easeOut" }}
                  className="ruled-sheet rounded-lg p-5 sm:p-7 max-w-2xl mx-auto relative"
                >
                  {/* Top of the paper sheet: filename + Rubber Stamp landing */}
                  <div className="flex flex-wrap items-start justify-between gap-4 pb-4 border-b" style={{ borderColor: "var(--border)" }}>
                    <div className="flex items-start gap-3 min-w-0">
                      <div
                        className="h-10 w-10 rounded-lg flex items-center justify-center shrink-0"
                        style={{
                          backgroundColor: "var(--cobalt-soft)",
                          color: "var(--cobalt)",
                        }}
                      >
                        <FilePdfIcon size={22} weight="duotone" />
                      </div>
                      <div className="min-w-0">
                        <div className="text-[13px] font-medium" style={{ color: "var(--ink-subtle)" }}>
                          {uploading ? tr.sheetHeadingProcessing : tr.sheetHeadingDone}
                        </div>
                        <div
                          className="font-heading font-semibold text-[16px] truncate"
                          style={{ color: "var(--ink)" }}
                          dir="ltr"
                        >
                          {selectedName}
                        </div>
                      </div>
                    </div>

                    {/* Signature Rubber Stamp (lands once backend responds, <400ms) */}
                    <AnimatePresence>
                      {result && (
                        <motion.div
                          key={result.verdict}
                          initial={{ scale: 1.55, opacity: 0, rotate: lang === "ar" ? 12 : -12 }}
                          animate={{ scale: 1, opacity: 1, rotate: lang === "ar" ? 4 : -4 }}
                          transition={{
                            duration: 0.34,
                            ease: [0.22, 1, 0.36, 1],
                          }}
                          className="rubber-stamp text-[15px] shrink-0"
                          style={
                            isPosted
                              ? {
                                  color: "var(--green)",
                                  borderColor: "var(--green)",
                                  backgroundColor: "var(--green-soft)",
                                }
                              : isDuplicate
                                ? {
                                    color: "var(--red)",
                                    borderColor: "var(--red)",
                                    backgroundColor: "var(--red-soft)",
                                  }
                                : {
                                    color: "var(--ink)",
                                    borderColor: "var(--ink)",
                                    backgroundColor: "var(--yellow)",
                                  }
                          }
                        >
                          {isPosted ? (
                            <CheckCircleIcon size={18} weight="bold" />
                          ) : isDuplicate ? (
                            <ProhibitIcon size={18} weight="bold" />
                          ) : (
                            <WarningCircleIcon size={18} weight="bold" />
                          )}
                          <span>
                            {isPosted
                              ? tr.stampPosted
                              : isDuplicate
                                ? tr.stampDuplicate
                                : tr.stampNeedsLook}
                          </span>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>

                  {/* Ruled Checklist of Real Stages */}
                  <ol className="divide-y my-2" style={{ borderColor: "var(--border)" }}>
                    {stages.map((s) => (
                      <li
                        key={s.title}
                        className="py-3 flex items-start justify-between gap-3"
                        style={{ borderColor: "var(--border)" }}
                      >
                        <div className="flex items-start gap-3 min-w-0">
                          <div className="mt-0.5">{renderStageIcon(s.state)}</div>
                          <div className="min-w-0">
                            <div
                              className="font-heading font-semibold text-[15px]"
                              style={{
                                color:
                                  s.state === "waiting" || s.state === "skipped"
                                    ? "var(--ink-subtle)"
                                    : "var(--ink)",
                              }}
                            >
                              {s.title}
                            </div>
                            <div className="text-[14px]" style={{ color: "var(--ink-muted)" }}>
                              {s.hint}
                            </div>
                          </div>
                        </div>

                        <span
                          className="text-[13px] font-medium shrink-0 pt-0.5"
                          style={{
                            color:
                              s.state === "done"
                                ? "var(--green)"
                                : s.state === "failed"
                                  ? "var(--red)"
                                  : s.state === "active"
                                    ? "var(--cobalt)"
                                    : "var(--ink-subtle)",
                          }}
                        >
                          {s.state === "done"
                            ? tr.stageDone
                            : s.state === "flagged"
                              ? tr.stageFlagged
                              : s.state === "failed"
                                ? tr.stageFailed
                                : s.state === "waiting"
                                  ? tr.stageWaiting
                                  : ""}
                        </span>
                      </li>
                    ))}
                  </ol>

                  {/* Outcome explanation + Discrepancies + Next Action + Expandable Details */}
                  {result && (
                    <div
                      className="mt-4 pt-4 border-t space-y-4"
                      style={{ borderColor: "var(--border)" }}
                    >
                      <p className="text-[15px] font-medium" style={{ color: "var(--ink)" }}>
                        {isPosted
                          ? tr.outcomePostedTitle
                          : isDuplicate
                            ? tr.outcomeDuplicateTitle
                            : tr.outcomeNeedsLookTitle}
                      </p>

                      {result.discrepancies.length > 0 && (
                        <div className="space-y-2">
                          <h3
                            className="font-heading font-semibold text-[14px]"
                            style={{ color: "var(--ink)" }}
                          >
                            {tr.whatNeedsAttention}
                          </h3>
                          <ul className="space-y-2">
                            {result.discrepancies.map((d, idx) => (
                              <li
                                key={`${d.code}-${idx}`}
                                className="rounded-lg px-3.5 py-2.5 text-[14px] flex items-start gap-2.5 border"
                                style={
                                  d.severity === "REJECT"
                                    ? {
                                        backgroundColor: "var(--red-soft)",
                                        borderColor: "var(--red-border)",
                                        color: "var(--ink)",
                                      }
                                    : {
                                        backgroundColor: "var(--yellow-soft)",
                                        borderColor: "var(--yellow-border)",
                                        color: "var(--ink)",
                                      }
                                }
                              >
                                <WarningCircleIcon
                                  size={18}
                                  weight="fill"
                                  color={d.severity === "REJECT" ? "var(--red)" : "var(--ink)"}
                                  className="mt-0.5 shrink-0"
                                />
                                <span>{explainDiscrepancy(d, lang)}</span>
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {/* Primary Next-Step Actions */}
                      <div className="flex flex-wrap items-center gap-2.5 pt-1">
                        {isPosted && (
                          <button
                            type="button"
                            onClick={onOpenLedger}
                            className="inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-[15px] font-semibold text-white cursor-pointer"
                            style={{ backgroundColor: "var(--green)" }}
                          >
                            <span>{tr.inspectLedger}</span>
                            <ArrowRightIcon size={17} mirrored={lang === "ar"} />
                          </button>
                        )}
                        {!isPosted && !isDuplicate && result.document_id !== null && (
                          <button
                            type="button"
                            onClick={() => onOpenReviewDoc(result.document_id!)}
                            className="inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-[15px] font-semibold text-white cursor-pointer"
                            style={{ backgroundColor: "var(--cobalt)" }}
                          >
                            <span>{tr.openInReview}</span>
                            <ArrowRightIcon size={17} mirrored={lang === "ar"} />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={resetSheet}
                          className="inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-[15px] font-medium border cursor-pointer"
                          style={{
                            borderColor: "var(--border-strong)",
                            backgroundColor: "var(--surface)",
                            color: "var(--ink)",
                          }}
                        >
                          <TrayArrowDownIcon size={17} />
                          <span>{tr.uploadAnother}</span>
                        </button>
                      </div>

                      {/* Expandable Technical Details */}
                      <div className="pt-2">
                        <button
                          type="button"
                          onClick={() => setDetailsOpen((o) => !o)}
                          aria-expanded={detailsOpen}
                          className="inline-flex items-center gap-1.5 text-[14px] font-medium cursor-pointer"
                          style={{ color: "var(--ink-muted)" }}
                        >
                          <CaretDownIcon
                            size={15}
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
                              <dl
                                className="mt-2.5 rounded-lg border p-3.5 text-[14px] space-y-1.5 tabular-nums"
                                style={{
                                  backgroundColor: "var(--surface-subtle)",
                                  borderColor: "var(--border)",
                                  color: "var(--ink-muted)",
                                }}
                              >
                                {result.document_id !== null && (
                                  <div className="flex flex-wrap justify-between gap-2">
                                    <dt>{tr.documentNumberLabel}</dt>
                                    <dd className="font-semibold" style={{ color: "var(--ink)" }}>
                                      #{result.document_id}
                                    </dd>
                                  </div>
                                )}
                                <div className="flex flex-wrap justify-between gap-2">
                                  <dt>{tr.correlationId}</dt>
                                  <dd style={{ color: "var(--ink)" }} dir="ltr">
                                    {result.correlation_id}
                                  </dd>
                                </div>
                                {result.journal_entry_number && (
                                  <div className="flex flex-wrap justify-between gap-2">
                                    <dt>{tr.journalEntry}</dt>
                                    <dd className="font-semibold" style={{ color: "var(--green)" }} dir="ltr">
                                      {result.journal_entry_number}
                                    </dd>
                                  </div>
                                )}
                                {result.duplicate_of_document_id && (
                                  <div className="flex flex-wrap justify-between gap-2">
                                    <dt>{tr.duplicateOf}</dt>
                                    <dd className="font-semibold" style={{ color: "var(--red)" }}>
                                      #{result.duplicate_of_document_id}
                                    </dd>
                                  </div>
                                )}
                                {result.discrepancies.length > 0 && (
                                  <div className="pt-1.5 border-t" style={{ borderColor: "var(--border)" }}>
                                    {result.discrepancies.map((d, i) => (
                                      <div key={`${d.code}-tech-${i}`} className="text-[13px]" dir="ltr">
                                        {d.code}
                                        {d.field_name ? ` (${d.field_name})` : ""}: {d.message}
                                      </div>
                                    ))}
                                  </div>
                                )}
                              </dl>
                            </motion.div>
                          )}
                        </AnimatePresence>
                      </div>
                    </div>
                  )}
                </motion.div>
              )}
            </AnimatePresence>
          </motion.div>

          {/* Subtle physical paper tray lip notch */}
          <div className="flex justify-center pt-2.5 pb-0.5" aria-hidden="true">
            <div
              className="h-1.5 w-20 rounded-full"
              style={{ backgroundColor: "var(--border-strong)" }}
            />
          </div>
        </div>

        {/* Validation / Upload Error */}
        <AnimatePresence>
          {error && (
            <motion.div
              role="alert"
              initial={{ opacity: 0, y: -4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.18, ease: "easeOut" }}
              className="mt-3 rounded-xl border px-4 py-3.5 flex flex-wrap items-center justify-between gap-3"
              style={{
                backgroundColor: "var(--red-soft)",
                borderColor: "var(--red-border)",
                color: "var(--ink)",
              }}
            >
              <div className="flex items-center gap-2.5 text-[15px]">
                <XCircleIcon size={20} weight="fill" color="var(--red)" className="shrink-0" />
                <span>{error}</span>
              </div>
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  inputRef.current?.click();
                }}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[14px] font-semibold border cursor-pointer"
                style={{
                  backgroundColor: "var(--surface)",
                  borderColor: "var(--red-border)",
                  color: "var(--red)",
                }}
              >
                <ArrowCounterClockwiseIcon size={15} />
                <span>{tr.tryAnotherFile}</span>
              </button>
            </motion.div>
          )}
        </AnimatePresence>
      </section>

      {/* Recent Invoices List */}
      <section aria-labelledby="recent-invoices-heading" className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2
              id="recent-invoices-heading"
              className="font-heading font-semibold text-lg"
              style={{ color: "var(--ink)" }}
            >
              {tr.recentTitle}
            </h2>
            <p className="text-[14px]" style={{ color: "var(--ink-muted)" }}>
              {tr.recentSubtitle}
            </p>
          </div>
          {recent.length > 0 && (
            <button
              type="button"
              onClick={onOpenHistory}
              className="inline-flex items-center gap-1 text-[14px] font-medium cursor-pointer"
              style={{ color: "var(--cobalt)" }}
            >
              <span>{tr.viewAllHistory}</span>
              <ArrowRightIcon size={15} mirrored={lang === "ar"} />
            </button>
          )}
        </div>

        <div className="desk-surface rounded-xl overflow-hidden">
          {recentLoading ? (
            <div className="p-6 text-[15px] flex items-center gap-2.5" style={{ color: "var(--ink-muted)" }}>
              <CircleNotchIcon size={18} className="animate-spin" color="var(--cobalt)" />
              <span>{tr.recentLoading}</span>
            </div>
          ) : recentError ? (
            <div className="p-6 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-[15px]" style={{ color: "var(--red)" }}>
                <WarningCircleIcon size={19} weight="fill" />
                <span>{recentError}</span>
              </div>
              <button
                type="button"
                onClick={() => void loadRecent()}
                className="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-[14px] font-semibold border cursor-pointer"
                style={{
                  borderColor: "var(--border-strong)",
                  color: "var(--ink)",
                  backgroundColor: "var(--surface)",
                }}
              >
                <ArrowCounterClockwiseIcon size={15} />
                <span>{tr.recentRetry}</span>
              </button>
            </div>
          ) : recent.length === 0 ? (
            <div className="p-8 text-center space-y-1">
              <div className="font-heading font-semibold text-[16px]" style={{ color: "var(--ink)" }}>
                {tr.recentEmptyTitle}
              </div>
              <p className="text-[15px]" style={{ color: "var(--ink-muted)" }}>
                {tr.recentEmptyBody}
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-start border-collapse">
                <thead>
                  <tr
                    className="border-b text-[14px] font-heading font-semibold"
                    style={{
                      backgroundColor: "var(--surface-subtle)",
                      borderColor: "var(--border)",
                      color: "var(--ink-muted)",
                    }}
                  >
                    <th className="py-3 px-4 text-start">{tr.colInvoice}</th>
                    <th className="py-3 px-4 text-start">{tr.colDate}</th>
                    <th className="py-3 px-4 text-end">{tr.colAmount}</th>
                    <th className="py-3 px-4 text-end">{tr.colStatus}</th>
                  </tr>
                </thead>
                <tbody className="divide-y text-[15px]" style={{ borderColor: "var(--border)" }}>
                  {recent.map((doc) => {
                    const clickable = doc.state === "EXCEPTION_REVIEW" || doc.state === "POSTED";
                    return (
                      <tr
                        key={doc.id}
                        onClick={() => {
                          if (doc.state === "EXCEPTION_REVIEW") {
                            onOpenReviewDoc(doc.id);
                          } else if (doc.state === "POSTED") {
                            onOpenLedger();
                          }
                        }}
                        className={`transition-colors ${clickable ? "cursor-pointer hover:bg-[#F5F8FF]" : ""}`}
                        style={{ borderColor: "var(--border)" }}
                      >
                        <td className="py-3.5 px-4 text-start">
                          <div className="font-medium" style={{ color: "var(--ink)" }}>
                            <span dir="ltr" className="inline-block">
                              {doc.normalized_invoice_number || doc.filename}
                            </span>
                          </div>
                          {doc.normalized_invoice_number && (
                            <div
                              className="text-[13px] truncate max-w-[260px]"
                              style={{ color: "var(--ink-subtle)" }}
                            >
                              <span dir="ltr" className="inline-block">
                                {doc.filename}
                              </span>
                            </div>
                          )}
                        </td>
                        <td
                          className="py-3.5 px-4 whitespace-nowrap tabular-nums"
                          style={{ color: "var(--ink-muted)" }}
                        >
                          {formatDateShort(doc.invoice_date || doc.created_at, lang)}
                        </td>
                        <td
                          className="py-3.5 px-4 text-end whitespace-nowrap tabular-nums font-medium"
                          style={{ color: "var(--ink)" }}
                        >
                          {doc.total_amount ? (
                            <span dir="ltr">
                              {doc.total_amount} {doc.currency || ""}
                            </span>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="py-3.5 px-4 text-end whitespace-nowrap">
                          {renderStatusBadge(doc)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
