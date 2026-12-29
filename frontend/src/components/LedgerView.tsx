import {
  ArrowCounterClockwiseIcon,
  ArrowUUpLeftIcon,
  CheckCircleIcon,
  CircleNotchIcon,
  LockSimpleIcon,
  MagnifyingGlassIcon,
  PencilSimpleIcon,
  WarningCircleIcon,
  XCircleIcon,
} from "@phosphor-icons/react";
import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../api";
import { t } from "../i18n";
import type { Lang, LedgerResponse, PurchaseOrder, User, Vendor } from "../types";
import { formatDateShort } from "../utils/plainCopy";

interface Props {
  lang: Lang;
  token: string;
  user: User;
  onLedgerChanged?: () => void;
}

type SubTab = "journal" | "pos" | "vendors";

function sumMoney(values: string[]): string {
  const cents = values.reduce((acc, raw) => acc + Math.round((Number(raw) || 0) * 100), 0);
  return (cents / 100).toFixed(2);
}

function pct(num: string, den: string): number {
  const n = Number(num) || 0;
  const d = Number(den) || 0;
  if (d <= 0) return 0;
  return Math.max(0, Math.min(100, (n / d) * 100));
}

export function LedgerView({ lang, token, user, onLedgerChanged }: Props) {
  const tr = t(lang);
  const [tab, setTab] = useState<SubTab>("journal");
  const [ledger, setLedger] = useState<LedgerResponse | null>(null);
  const [pos, setPos] = useState<PurchaseOrder[]>([]);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Search & filters
  const [search, setSearch] = useState("");
  const [entryTypeFilter, setEntryTypeFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");

  // Reversal inline drawer
  const [reversingEntryId, setReversingEntryId] = useState<number | null>(null);
  const [reverseReason, setReverseReason] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Vendor inline edit (admin only)
  const [editingVendorId, setEditingVendorId] = useState<number | null>(null);
  const [editStatus, setEditStatus] = useState("");
  const [editIban, setEditIban] = useState("");

  async function refresh() {
    setLoading(true);
    setError(null);
    try {
      const [l, p, v] = await Promise.all([
        api.getLedger(token),
        api.getPurchaseOrders(token),
        api.getVendors(token),
      ]);
      setLedger(l);
      setPos(p);
      setVendors(v);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : lang === "ar"
            ? "تعذّر تحميل بيانات الدفتر."
            : "Couldn't load the ledger."
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  async function submitReversal() {
    if (!reversingEntryId || !reverseReason.trim()) return;
    setError(null);
    setSubmitting(true);
    try {
      await api.reverseLedgerEntry(token, reversingEntryId, reverseReason.trim());
      setReversingEntryId(null);
      setReverseReason("");
      await refresh();
      onLedgerChanged?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reverse this entry.");
    } finally {
      setSubmitting(false);
    }
  }

  async function saveVendorEdit(vendorId: number) {
    setError(null);
    setSubmitting(true);
    try {
      await api.updateVendor(token, vendorId, { status: editStatus, iban: editIban });
      setEditingVendorId(null);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update supplier.");
    } finally {
      setSubmitting(false);
    }
  }

  const isAdmin = user.role === "admin";
  const reversedIds = useMemo(
    () =>
      new Set(
        (ledger?.entries ?? [])
          .map((e) => e.reverses_entry_id)
          .filter((id): id is number => id !== null && id !== undefined)
      ),
    [ledger]
  );

  const q = search.trim().toLowerCase();

  const filteredEntries = useMemo(() => {
    if (!ledger) return [];
    return ledger.entries.filter((e) => {
      if (entryTypeFilter !== "ALL" && e.entry_type !== entryTypeFilter) return false;
      if (!q) return true;
      const blob = [
        e.entry_number,
        e.description,
        e.currency,
        e.posting_date,
        ...e.lines.map((l) => `${l.account_code} ${l.account_name} ${l.memo ?? ""}`),
      ]
        .join(" ")
        .toLowerCase();
      return blob.includes(q);
    });
  }, [ledger, entryTypeFilter, q]);

  const filteredPos = useMemo(() => {
    return pos.filter((po) => {
      if (statusFilter !== "ALL" && po.status !== statusFilter) return false;
      if (!q) return true;
      const blob = [
        po.po_number,
        po.vendor_code,
        po.vendor_name_en,
        po.vendor_name_ar,
        po.currency,
        ...po.goods_receipts.map((g) => g.grn_number),
      ]
        .join(" ")
        .toLowerCase();
      return blob.includes(q);
    });
  }, [pos, statusFilter, q]);

  const filteredVendors = useMemo(() => {
    return vendors.filter((v) => {
      if (statusFilter !== "ALL" && v.status !== statusFilter) return false;
      if (!q) return true;
      const blob = [v.code, v.name_en, v.name_ar, v.tax_id, v.iban, v.country_code, v.currency]
        .join(" ")
        .toLowerCase();
      return blob.includes(q);
    });
  }, [vendors, statusFilter, q]);

  function entryTypeBadge(et: string) {
    if (et === "INVOICE_POSTING") {
      return (
        <span
          className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--green-soft)", color: "var(--green)" }}
        >
          <CheckCircleIcon size={14} weight="fill" />
          <span>{lang === "ar" ? "ترحيل فاتورة" : "Invoice posting"}</span>
        </span>
      );
    }
    if (et === "REVERSAL") {
      return (
        <span
          className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--red-soft)", color: "var(--red)" }}
        >
          <ArrowUUpLeftIcon size={14} weight="bold" />
          <span>{lang === "ar" ? "قيد عكسي" : "Reversal"}</span>
        </span>
      );
    }
    return (
      <span
        className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[13px] font-semibold"
        style={{ backgroundColor: "var(--cobalt-soft)", color: "var(--cobalt)" }}
      >
        <span>{lang === "ar" ? "سند استلام" : "Goods receipt"}</span>
      </span>
    );
  }

  function vendorStatusBadge(status: string) {
    if (status === "APPROVED") {
      return (
        <span
          className="inline-flex items-center gap-1 rounded-md px-2.5 py-0.5 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--green-soft)", color: "var(--green)" }}
        >
          <CheckCircleIcon size={14} weight="fill" />
          <span>{lang === "ar" ? "معتمد" : "Approved"}</span>
        </span>
      );
    }
    if (status === "PENDING") {
      return (
        <span
          className="inline-flex items-center gap-1 rounded-md px-2.5 py-0.5 text-[13px] font-semibold"
          style={{ backgroundColor: "var(--yellow)", color: "var(--ink)" }}
        >
          <WarningCircleIcon size={14} weight="bold" />
          <span>{lang === "ar" ? "بانتظار الاعتماد" : "Pending"}</span>
        </span>
      );
    }
    return (
      <span
        className="inline-flex items-center gap-1 rounded-md px-2.5 py-0.5 text-[13px] font-semibold"
        style={{ backgroundColor: "var(--red-soft)", color: "var(--red)" }}
      >
        <XCircleIcon size={14} weight="fill" />
        <span>{lang === "ar" ? "موقوف" : "Blocked"}</span>
      </span>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header + Balance Badge */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="font-heading font-bold text-2xl sm:text-[28px] tracking-tight" style={{ color: "var(--ink)" }}>
            {tr.tabJournal}
          </h1>
          <p className="text-[15px]" style={{ color: "var(--ink-muted)" }}>
            {lang === "ar"
              ? "القيود المرحّلة وأوامر الشراء وسندات الاستلام ودليل الموردين."
              : "Posted journal entries, purchase orders, goods received, and approved suppliers."}
          </p>
        </div>

        {ledger && (
          <div
            className="inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 text-[14px] font-semibold tabular-nums"
            style={
              ledger.all_balanced
                ? {
                    backgroundColor: "var(--green-soft)",
                    borderColor: "var(--green-border)",
                    color: "var(--green)",
                  }
                : {
                    backgroundColor: "var(--red-soft)",
                    borderColor: "var(--red-border)",
                    color: "var(--red)",
                  }
            }
          >
            {ledger.all_balanced ? (
              <CheckCircleIcon size={18} weight="fill" />
            ) : (
              <WarningCircleIcon size={18} weight="fill" />
            )}
            <span>
              {ledger.all_balanced ? tr.allBalanced : tr.imbalancedWarn} ({ledger.entry_count}{" "}
              {tr.entriesCount})
            </span>
          </div>
        )}
      </div>

      {/* Sub-Tabs + Search & Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="Ledger sections"
          className="inline-flex flex-wrap items-center gap-1 p-1 rounded-xl border"
          style={{
            backgroundColor: "var(--surface)",
            borderColor: "var(--border)",
          }}
        >
          {(
            [
              ["journal", tr.tabJournal],
              ["pos", tr.tabPOs],
              ["vendors", tr.tabVendors],
            ] as const
          ).map(([k, label]) => {
            const active = tab === k;
            return (
              <button
                key={k}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setTab(k);
                  setSearch("");
                  setEntryTypeFilter("ALL");
                  setStatusFilter("ALL");
                }}
                className="rounded-lg px-3.5 py-1.5 text-[14px] font-semibold transition-colors cursor-pointer"
                style={
                  active
                    ? { backgroundColor: "var(--cobalt)", color: "#FFFFFF" }
                    : { color: "var(--ink-muted)" }
                }
              >
                {label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <MagnifyingGlassIcon
              size={17}
              color="var(--ink-subtle)"
              className="pointer-events-none absolute top-1/2 -translate-y-1/2 start-3"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={
                lang === "ar" ? "ابحث بالرقم أو المورد أو الحساب…" : "Search number, supplier, account…"
              }
              className="rounded-lg border ps-9 pe-3 py-2 text-[14px] w-64"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border-strong)",
                color: "var(--ink)",
              }}
            />
          </div>

          {tab === "journal" && (
            <select
              value={entryTypeFilter}
              onChange={(e) => setEntryTypeFilter(e.target.value)}
              aria-label="Filter entry type"
              className="rounded-lg border px-3 py-2 text-[14px]"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border-strong)",
                color: "var(--ink)",
              }}
            >
              <option value="ALL">{lang === "ar" ? "كل الأنواع" : "All entry types"}</option>
              <option value="INVOICE_POSTING">
                {lang === "ar" ? "ترحيل فاتورة" : "Invoice posting"}
              </option>
              <option value="GOODS_RECEIPT">
                {lang === "ar" ? "سند استلام" : "Goods receipt"}
              </option>
              <option value="REVERSAL">{lang === "ar" ? "قيد عكسي" : "Reversal"}</option>
            </select>
          )}

          {tab === "pos" && (
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter order status"
              className="rounded-lg border px-3 py-2 text-[14px]"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border-strong)",
                color: "var(--ink)",
              }}
            >
              <option value="ALL">{lang === "ar" ? "كل الحالات" : "All statuses"}</option>
              <option value="OPEN">{lang === "ar" ? "مفتوح" : "Open"}</option>
              <option value="CLOSED">{lang === "ar" ? "مغلق" : "Closed"}</option>
            </select>
          )}

          {tab === "vendors" && (
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter supplier status"
              className="rounded-lg border px-3 py-2 text-[14px]"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border-strong)",
                color: "var(--ink)",
              }}
            >
              <option value="ALL">{lang === "ar" ? "كل الحالات" : "All statuses"}</option>
              <option value="APPROVED">{lang === "ar" ? "معتمد" : "Approved"}</option>
              <option value="PENDING">{lang === "ar" ? "بانتظار الاعتماد" : "Pending"}</option>
              <option value="BLOCKED">{lang === "ar" ? "موقوف" : "Blocked"}</option>
            </select>
          )}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border px-4 py-3 text-[15px] flex items-center justify-between gap-3"
          style={{
            backgroundColor: "var(--red-soft)",
            borderColor: "var(--red-border)",
            color: "var(--ink)",
          }}
        >
          <div className="flex items-center gap-2">
            <XCircleIcon size={19} weight="fill" color="var(--red)" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={() => void refresh()}
            className="inline-flex items-center gap-1.5 text-[14px] font-semibold cursor-pointer"
            style={{ color: "var(--red)" }}
          >
            <ArrowCounterClockwiseIcon size={15} />
            <span>{tr.recentRetry}</span>
          </button>
        </div>
      )}

      {loading && !ledger ? (
        <div className="desk-surface rounded-xl p-10 text-center text-[15px] flex items-center justify-center gap-2.5" style={{ color: "var(--ink-muted)" }}>
          <CircleNotchIcon size={20} className="animate-spin" color="var(--cobalt)" />
          <span>{tr.loadingText}</span>
        </div>
      ) : tab === "journal" && ledger ? (
        filteredEntries.length === 0 ? (
          <div className="desk-surface rounded-xl p-10 text-center text-[15px]" style={{ color: "var(--ink-muted)" }}>
            {lang === "ar"
              ? "لا توجد قيود تطابق بحثك. جرّب مسح الفلتر."
              : "No ledger entries match your filter. Try clearing the search."}
          </div>
        ) : (
          <div className="space-y-4">
            {filteredEntries.map((entry) => {
              const totalDr = sumMoney(entry.lines.map((ln) => ln.debit));
              const totalCr = sumMoney(entry.lines.map((ln) => ln.credit));
              const canReverse =
                isAdmin && entry.entry_type !== "REVERSAL" && !reversedIds.has(entry.id);

              return (
                <article
                  key={entry.id}
                  className="desk-surface rounded-xl overflow-hidden"
                >
                  {/* Entry Header */}
                  <div
                    className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b"
                    style={{
                      backgroundColor: "var(--surface-subtle)",
                      borderColor: "var(--border)",
                    }}
                  >
                    <div className="flex flex-wrap items-center gap-2.5">
                      <span
                        className="font-heading font-bold text-[15px] tabular-nums"
                        style={{ color: "var(--ink)" }}
                        dir="ltr"
                      >
                        {entry.entry_number}
                      </span>
                      {entryTypeBadge(entry.entry_type)}
                      <span className="text-[14px]" style={{ color: "var(--ink-muted)" }}>
                        {entry.description}
                      </span>
                    </div>

                    <div className="flex items-center gap-3">
                      <span className="text-[14px] tabular-nums" style={{ color: "var(--ink-muted)" }}>
                        {formatDateShort(entry.posting_date, lang)} · {entry.currency}
                      </span>
                      {canReverse && (
                        <button
                          type="button"
                          onClick={() => {
                            setReversingEntryId(entry.id);
                            setReverseReason("");
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border px-3 py-1 text-[13px] font-semibold cursor-pointer"
                          style={{
                            backgroundColor: "var(--surface)",
                            borderColor: "var(--red-border)",
                            color: "var(--red)",
                          }}
                        >
                          <ArrowUUpLeftIcon size={14} weight="bold" />
                          <span>{tr.reverseBtn}</span>
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Inline Reversal Drawer */}
                  <AnimatePresence>
                    {reversingEntryId === entry.id && (
                      <motion.div
                        initial={{ opacity: 0, height: 0 }}
                        animate={{ opacity: 1, height: "auto" }}
                        exit={{ opacity: 0, height: 0 }}
                        transition={{ duration: 0.18, ease: "easeOut" }}
                        className="overflow-hidden"
                      >
                        <div
                          className="px-4 py-3 border-b flex flex-wrap items-center gap-2"
                          style={{
                            backgroundColor: "var(--red-soft)",
                            borderColor: "var(--red-border)",
                          }}
                        >
                          <input
                            type="text"
                            value={reverseReason}
                            onChange={(e) => setReverseReason(e.target.value)}
                            placeholder={tr.reverseReasonPrompt}
                            className="flex-1 min-w-[220px] rounded-lg border px-3 py-2 text-[14px]"
                            style={{
                              backgroundColor: "var(--surface)",
                              borderColor: "var(--red-border)",
                              color: "var(--ink)",
                            }}
                          />
                          <button
                            type="button"
                            onClick={() => void submitReversal()}
                            disabled={submitting || !reverseReason.trim()}
                            className="rounded-lg px-3.5 py-2 text-[14px] font-semibold text-white cursor-pointer disabled:opacity-45"
                            style={{ backgroundColor: "var(--red)" }}
                          >
                            {tr.confirmReverse}
                          </button>
                          <button
                            type="button"
                            onClick={() => setReversingEntryId(null)}
                            className="rounded-lg border px-3 py-2 text-[14px] font-medium cursor-pointer"
                            style={{
                              backgroundColor: "var(--surface)",
                              borderColor: "var(--border-strong)",
                              color: "var(--ink)",
                            }}
                          >
                            {tr.cancel}
                          </button>
                        </div>
                      </motion.div>
                    )}
                  </AnimatePresence>

                  {/* Clean Ruled Table with Sticky Header */}
                  <div className="overflow-x-auto max-h-80 overflow-y-auto">
                    <table className="w-full text-[15px] border-collapse">
                      <thead
                        className="sticky top-0 z-10"
                        style={{ backgroundColor: "var(--surface)" }}
                      >
                        <tr
                          className="border-b text-[13px] font-heading font-semibold"
                          style={{ borderColor: "var(--border)", color: "var(--ink-muted)" }}
                        >
                          <th className="px-4 py-2.5 text-start">{tr.account}</th>
                          <th className="px-4 py-2.5 text-start">{tr.memo}</th>
                          <th className="px-4 py-2.5 text-end">{tr.debit}</th>
                          <th className="px-4 py-2.5 text-end">{tr.credit}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                        {entry.lines.map((ln) => (
                          <tr key={ln.id} style={{ borderColor: "var(--border)" }}>
                            <td className="px-4 py-2.5 font-medium" style={{ color: "var(--ink)" }}>
                              <span className="tabular-nums" style={{ color: "var(--ink-subtle)" }}>
                                {ln.account_code}
                              </span>{" "}
                              · {ln.account_name}
                            </td>
                            <td className="px-4 py-2.5" style={{ color: "var(--ink-muted)" }}>
                              {ln.memo ?? "—"}
                            </td>
                            <td
                              className="px-4 py-2.5 text-end tabular-nums font-medium"
                              style={{ color: Number(ln.debit) > 0 ? "var(--ink)" : "var(--ink-subtle)" }}
                            >
                              <span dir="ltr" className="inline-block">
                                {Number(ln.debit) > 0 ? Number(ln.debit).toFixed(2) : "—"}
                              </span>
                            </td>
                            <td
                              className="px-4 py-2.5 text-end tabular-nums font-medium"
                              style={{ color: Number(ln.credit) > 0 ? "var(--ink)" : "var(--ink-subtle)" }}
                            >
                              <span dir="ltr" className="inline-block">
                                {Number(ln.credit) > 0 ? Number(ln.credit).toFixed(2) : "—"}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                      <tfoot>
                        <tr
                          className="border-t font-heading font-semibold"
                          style={{
                            backgroundColor: "var(--surface-subtle)",
                            borderColor: "var(--border-strong)",
                            color: "var(--ink)",
                          }}
                        >
                          <td className="px-4 py-2.5" colSpan={2}>
                            {tr.totalLabel} ({entry.currency})
                          </td>
                          <td className="px-4 py-2.5 text-end tabular-nums" style={{ color: "var(--green)" }}>
                            <span dir="ltr" className="inline-block">
                              {totalDr}
                            </span>
                          </td>
                          <td className="px-4 py-2.5 text-end tabular-nums" style={{ color: "var(--green)" }}>
                            <span dir="ltr" className="inline-block">
                              {totalCr}
                            </span>
                          </td>
                        </tr>
                      </tfoot>
                    </table>
                  </div>
                </article>
              );
            })}
          </div>
        )
      ) : tab === "pos" ? (
        <div className="desk-surface rounded-xl overflow-hidden">
          {filteredPos.length === 0 ? (
            <div className="p-10 text-center text-[15px]" style={{ color: "var(--ink-muted)" }}>
              {lang === "ar" ? "لا توجد أوامر شراء مطابقة." : "No purchase orders match your filter."}
            </div>
          ) : (
            <div className="overflow-x-auto max-h-[70vh] overflow-y-auto">
              <table className="w-full text-[15px] border-collapse">
                <thead
                  className="sticky top-0 z-10"
                  style={{ backgroundColor: "var(--surface-subtle)" }}
                >
                  <tr
                    className="border-b text-[13px] font-heading font-semibold"
                    style={{ borderColor: "var(--border)", color: "var(--ink-muted)" }}
                  >
                    <th className="px-4 py-3 text-start">{tr.fieldPoNo}</th>
                    <th className="px-4 py-3 text-start">{tr.colVendor}</th>
                    <th className="px-4 py-3 text-start">
                      {lang === "ar" ? "البنود والاستلام" : "Lines & receipts"}
                    </th>
                    <th className="px-4 py-3 text-end">{tr.colAmount}</th>
                    <th className="px-4 py-3 text-end">{tr.colStatus}</th>
                  </tr>
                </thead>
                <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                  {filteredPos.map((po) => (
                    <tr key={po.id} className="align-top" style={{ borderColor: "var(--border)" }}>
                      <td className="px-4 py-3.5 whitespace-nowrap">
                        <div className="font-heading font-semibold" style={{ color: "var(--ink)" }}>
                          <span dir="ltr" className="inline-block">
                            {po.po_number}
                          </span>
                        </div>
                        <div className="text-[13px] tabular-nums" style={{ color: "var(--ink-subtle)" }}>
                          {lang === "ar" ? "ينتهي" : "Expires"} {formatDateShort(po.expiry_date, lang)}
                        </div>
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="font-medium" style={{ color: "var(--ink)" }}>
                          {lang === "ar" ? po.vendor_name_ar : po.vendor_name_en}
                        </div>
                        <div className="text-[13px]" style={{ color: "var(--ink-subtle)" }}>
                          <span dir="ltr" className="inline-block">
                            {po.vendor_code}
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-3.5 min-w-[260px] space-y-2">
                        {po.lines.map((ln) => {
                          const recPct = pct(ln.received_qty, ln.ordered_qty);
                          const billPct = pct(ln.billed_qty, ln.received_qty || ln.ordered_qty);
                          return (
                            <div key={ln.id} className="space-y-1 text-[14px]">
                              <div className="flex flex-wrap justify-between gap-2">
                                <span className="font-medium" style={{ color: "var(--ink)" }}>
                                  {lang === "ar" ? ln.description_ar : ln.description_en}
                                </span>
                                <span className="tabular-nums text-[13px]" style={{ color: "var(--ink-muted)" }} dir="ltr">
                                  {tr.received} {ln.received_qty}/{ln.ordered_qty} · {tr.billed} {ln.billed_qty}
                                </span>
                              </div>
                              <div className="grid grid-cols-2 gap-1.5">
                                <div className="h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: "var(--border)" }}>
                                  <div
                                    className="h-full rounded-full"
                                    style={{ width: `${recPct}%`, backgroundColor: "var(--cobalt)" }}
                                  />
                                </div>
                                <div className="h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: "var(--border)" }}>
                                  <div
                                    className="h-full rounded-full"
                                    style={{ width: `${billPct}%`, backgroundColor: "var(--green)" }}
                                  />
                                </div>
                              </div>
                            </div>
                          );
                        })}
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {po.goods_receipts.length > 0 ? (
                            po.goods_receipts.map((g) => (
                              <span
                                key={g.id}
                                className="rounded-md px-2 py-0.5 text-[12px] font-semibold tabular-nums"
                                style={{
                                  backgroundColor: "var(--cobalt-soft)",
                                  color: "var(--cobalt)",
                                }}
                                dir="ltr"
                              >
                                {g.grn_number}
                              </span>
                            ))
                          ) : (
                            <span
                              className="rounded-md px-2 py-0.5 text-[12px] font-semibold"
                              style={{ backgroundColor: "var(--yellow)", color: "var(--ink)" }}
                            >
                              {tr.noGrn}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3.5 text-end whitespace-nowrap tabular-nums font-semibold" style={{ color: "var(--ink)" }}>
                        <span dir="ltr" className="inline-block">
                          {po.total_amount} {po.currency}
                        </span>
                      </td>
                      <td className="px-4 py-3.5 text-end whitespace-nowrap">
                        <span
                          className="inline-flex items-center gap-1 rounded-md px-2.5 py-0.5 text-[13px] font-semibold"
                          style={
                            po.status === "OPEN"
                              ? { backgroundColor: "var(--green-soft)", color: "var(--green)" }
                              : { backgroundColor: "var(--surface-subtle)", color: "var(--ink-muted)" }
                          }
                        >
                          {po.status === "OPEN"
                            ? lang === "ar"
                              ? "مفتوح"
                              : "Open"
                            : lang === "ar"
                              ? "مغلق"
                              : "Closed"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : (
        <div className="desk-surface rounded-xl overflow-hidden">
          {!isAdmin && (
            <div
              className="px-4 py-2.5 border-b text-[14px] flex items-center gap-2"
              style={{
                backgroundColor: "var(--surface-subtle)",
                borderColor: "var(--border)",
                color: "var(--ink-muted)",
              }}
            >
              <LockSimpleIcon size={16} />
              <span>{tr.adminOnlyEdit}</span>
            </div>
          )}
          <div className="overflow-x-auto max-h-[70vh] overflow-y-auto">
            <table className="w-full text-[15px] border-collapse">
              <thead
                className="sticky top-0 z-10"
                style={{ backgroundColor: "var(--surface-subtle)" }}
              >
                <tr
                  className="border-b text-[13px] font-heading font-semibold"
                  style={{ borderColor: "var(--border)", color: "var(--ink-muted)" }}
                >
                  <th className="px-4 py-3 text-start">{tr.colVendor}</th>
                  <th className="px-4 py-3 text-start">{tr.colTaxId}</th>
                  <th className="px-4 py-3 text-start">{tr.colIban}</th>
                  <th className="px-4 py-3 text-start">{tr.colStatus}</th>
                  {isAdmin && <th className="px-4 py-3 text-end">{tr.colAction}</th>}
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {filteredVendors.map((v) => {
                  const isEditing = editingVendorId === v.id;
                  return (
                    <tr key={v.id} className="hover:bg-[#F5F8FF] transition-colors" style={{ borderColor: "var(--border)" }}>
                      <td className="px-4 py-3.5">
                        <div className="font-medium" style={{ color: "var(--ink)" }}>
                          {lang === "ar" ? v.name_ar : v.name_en}
                        </div>
                        <div className="text-[13px]" style={{ color: "var(--ink-subtle)" }}>
                          <span dir="ltr" className="inline-block">
                            {v.code} · {v.country_code} · {v.currency}
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-3.5 tabular-nums" style={{ color: "var(--ink)" }}>
                        <span dir="ltr" className="inline-block">
                          {v.tax_id}
                        </span>
                      </td>
                      <td className="px-4 py-3.5 tabular-nums" style={{ color: "var(--ink)" }}>
                        {isEditing ? (
                          <input
                            type="text"
                            dir="ltr"
                            value={editIban}
                            onChange={(e) => setEditIban(e.target.value)}
                            className="w-64 rounded-lg border px-2.5 py-1.5 text-[14px]"
                            style={{
                              backgroundColor: "var(--surface)",
                              borderColor: "var(--cobalt)",
                              color: "var(--ink)",
                            }}
                          />
                        ) : (
                          <span dir="ltr" className="inline-block">
                            {v.iban}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3.5">
                        {isEditing ? (
                          <select
                            value={editStatus}
                            onChange={(e) => setEditStatus(e.target.value)}
                            className="rounded-lg border px-2.5 py-1.5 text-[14px]"
                            style={{
                              backgroundColor: "var(--surface)",
                              borderColor: "var(--cobalt)",
                              color: "var(--ink)",
                            }}
                          >
                            <option value="APPROVED">{lang === "ar" ? "معتمد" : "Approved"}</option>
                            <option value="PENDING">
                              {lang === "ar" ? "بانتظار الاعتماد" : "Pending"}
                            </option>
                            <option value="BLOCKED">{lang === "ar" ? "موقوف" : "Blocked"}</option>
                          </select>
                        ) : (
                          vendorStatusBadge(v.status)
                        )}
                      </td>
                      {isAdmin && (
                        <td className="px-4 py-3.5 text-end whitespace-nowrap">
                          {isEditing ? (
                            <div className="inline-flex items-center gap-1.5">
                              <button
                                type="button"
                                disabled={submitting}
                                onClick={() => void saveVendorEdit(v.id)}
                                className="rounded-lg px-3 py-1.5 text-[13px] font-semibold text-white cursor-pointer"
                                style={{ backgroundColor: "var(--green)" }}
                              >
                                {tr.saveVendor}
                              </button>
                              <button
                                type="button"
                                onClick={() => setEditingVendorId(null)}
                                className="rounded-lg border px-3 py-1.5 text-[13px] font-medium cursor-pointer"
                                style={{
                                  borderColor: "var(--border-strong)",
                                  color: "var(--ink)",
                                }}
                              >
                                {tr.cancel}
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              onClick={() => {
                                setEditingVendorId(v.id);
                                setEditStatus(v.status);
                                setEditIban(v.iban);
                              }}
                              className="inline-flex items-center gap-1 rounded-lg border px-3 py-1.5 text-[13px] font-semibold cursor-pointer"
                              style={{
                                borderColor: "var(--border-strong)",
                                backgroundColor: "var(--surface)",
                                color: "var(--ink)",
                              }}
                            >
                              <PencilSimpleIcon size={14} />
                              <span>{tr.editVendor}</span>
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
