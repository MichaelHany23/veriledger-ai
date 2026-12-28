import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { t } from "../i18n";
import type { Lang, LedgerResponse, PurchaseOrder, User, Vendor } from "../types";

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

  // Reversal modal state
  const [reversingEntryId, setReversingEntryId] = useState<number | null>(null);
  const [reverseReason, setReverseReason] = useState("");

  // Vendor inline edit state (admin only)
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
      setError(err instanceof ApiError ? err.message : "Failed to load ledger");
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
    try {
      await api.reverseLedgerEntry(token, reversingEntryId, reverseReason);
      setReversingEntryId(null);
      setReverseReason("");
      await refresh();
      onLedgerChanged?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Reversal failed");
    }
  }

  async function saveVendorEdit(vendorId: number) {
    setError(null);
    try {
      await api.updateVendor(token, vendorId, { status: editStatus, iban: editIban });
      setEditingVendorId(null);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Update failed");
    }
  }

  const isAdmin = user.role === "admin";
  const reversedIds = new Set(
    (ledger?.entries ?? [])
      .map((e) => e.reverses_entry_id)
      .filter((id): id is number => id !== null && id !== undefined)
  );

  return (
    <div className="space-y-5">
      {/* Sub-navigation + Balance Health */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              ["journal", tr.tabJournal],
              ["pos", tr.tabPOs],
              ["vendors", tr.tabVendors],
            ] as const
          ).map(([k, label]) => (
            <button
              key={k}
              type="button"
              onClick={() => setTab(k)}
              className={`rounded-xl px-4 py-2 text-xs font-semibold border transition ${
                tab === k
                  ? "border-emerald-400/50 bg-emerald-500/15 text-emerald-200 shadow-[inset_0_1px_0_rgba(255,255,255,0.2),0_6px_18px_-8px_rgba(16,185,129,0.55)]"
                  : "border-white/10 bg-slate-900/70 text-slate-400 hover:text-slate-100"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {ledger && (
          <div
            className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold ${
              ledger.all_balanced
                ? "border-emerald-400/40 bg-emerald-500/10 text-emerald-300 shadow-[0_0_16px_-6px_rgba(16,185,129,0.45)]"
                : "border-rose-400/40 bg-rose-500/10 text-rose-300"
            }`}
          >
            {ledger.all_balanced ? tr.allBalanced : tr.imbalancedWarn} ({ledger.entry_count}{" "}
            {tr.entriesCount})
          </div>
        )}
      </div>

      {error && (
        <div className="card-3d rounded-2xl border-rose-400/45 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      {loading && !ledger ? (
        <div className="card-3d rounded-2xl text-sm text-slate-400 p-10 text-center">
          {tr.loadingText}
        </div>
      ) : tab === "journal" && ledger ? (
        <div className="space-y-4">
          {ledger.entries.map((entry) => {
            const totalDr = sumMoney(entry.lines.map((ln) => ln.debit));
            const totalCr = sumMoney(entry.lines.map((ln) => ln.credit));
            const canReverse =
              isAdmin &&
              entry.entry_type !== "REVERSAL" &&
              !reversedIds.has(entry.id);
            const topEdge =
              entry.entry_type === "INVOICE_POSTING"
                ? "border-t-2 border-t-emerald-400/70"
                : entry.entry_type === "REVERSAL"
                  ? "border-t-2 border-t-rose-400/70"
                  : "border-t-2 border-t-sky-400/70";

            return (
              <div
                key={entry.id}
                className={`card-3d rounded-2xl overflow-hidden ${topEdge}`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-white/10 bg-slate-900/60">
                  <div className="flex items-center gap-2.5 flex-wrap">
                    <span className="font-mono text-xs font-bold text-white">
                      {entry.entry_number}
                    </span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold border ${
                        entry.entry_type === "INVOICE_POSTING"
                          ? "bg-emerald-500/15 text-emerald-300 border-emerald-400/30"
                          : entry.entry_type === "REVERSAL"
                            ? "bg-rose-500/15 text-rose-300 border-rose-400/30"
                            : "bg-sky-500/15 text-sky-300 border-sky-400/30"
                      }`}
                    >
                      {entry.entry_type}
                    </span>
                    <span className="text-xs text-slate-300">{entry.description}</span>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="text-xs font-mono text-slate-400" dir="ltr">
                      {entry.posting_date} · {entry.currency}
                    </span>
                    {canReverse && (
                      <button
                        type="button"
                        onClick={() => {
                          setReversingEntryId(entry.id);
                          setReverseReason("");
                        }}
                        className="btn-3d btn-3d-rose rounded-xl px-2.5 py-1 text-[11px]"
                      >
                        {tr.reverseBtn}
                      </button>
                    )}
                  </div>
                </div>

                {reversingEntryId === entry.id && (
                  <div className="px-4 py-3 bg-rose-950/35 border-b border-rose-500/30 flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={reverseReason}
                      onChange={(e) => setReverseReason(e.target.value)}
                      placeholder={tr.reverseReasonPrompt}
                      className="card-3d-inset flex-1 min-w-[240px] rounded-xl px-3 py-2 text-xs text-slate-100"
                    />
                    <button
                      type="button"
                      onClick={() => void submitReversal()}
                      disabled={!reverseReason.trim()}
                      className="btn-3d btn-3d-rose rounded-xl px-3.5 py-2 text-xs"
                    >
                      {tr.confirmReverse}
                    </button>
                    <button
                      type="button"
                      onClick={() => setReversingEntryId(null)}
                      className="btn-3d btn-3d-slate rounded-xl px-3 py-2 text-xs"
                    >
                      {tr.cancel}
                    </button>
                  </div>
                )}

                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="border-b border-white/10 text-slate-400">
                        <th className="px-4 py-2 text-start font-medium">{tr.account}</th>
                        <th className="px-4 py-2 text-start font-medium">{tr.memo}</th>
                        <th className="px-4 py-2 text-end font-medium">{tr.debit}</th>
                        <th className="px-4 py-2 text-end font-medium">{tr.credit}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/5">
                      {entry.lines.map((ln) => (
                        <tr key={ln.id}>
                          <td className="px-4 py-2 font-mono text-slate-200">
                            {ln.account_code} — {ln.account_name}
                          </td>
                          <td className="px-4 py-2 text-slate-400">{ln.memo ?? "—"}</td>
                          <td className="px-4 py-2 text-end font-mono text-emerald-300">
                            <span dir="ltr" className="inline-block">
                              {Number(ln.debit) > 0 ? Number(ln.debit).toFixed(2) : "—"}
                            </span>
                          </td>
                          <td className="px-4 py-2 text-end font-mono text-sky-300">
                            <span dir="ltr" className="inline-block">
                              {Number(ln.credit) > 0 ? Number(ln.credit).toFixed(2) : "—"}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                    <tfoot>
                      <tr className="border-t border-white/10 bg-slate-950/50 font-bold">
                        <td className="px-4 py-2.5 text-slate-200" colSpan={2}>
                          {tr.totalLabel} ({entry.currency})
                        </td>
                        <td className="px-4 py-2.5 text-end font-mono text-emerald-200">
                          <span dir="ltr" className="inline-block">{totalDr}</span>
                        </td>
                        <td className="px-4 py-2.5 text-end font-mono text-sky-200">
                          <span dir="ltr" className="inline-block">{totalCr}</span>
                        </td>
                      </tr>
                    </tfoot>
                  </table>
                </div>
              </div>
            );
          })}
        </div>
      ) : tab === "pos" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {pos.map((po) => (
            <div key={po.id} className="card-3d card-3d-hover rounded-2xl p-4 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-mono text-sm font-bold text-white">
                    {po.po_number}
                  </div>
                  <div className="text-xs text-slate-300 mt-0.5">
                    {lang === "ar" ? po.vendor_name_ar : po.vendor_name_en} ({po.vendor_code})
                  </div>
                </div>
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${
                    po.status === "OPEN"
                      ? "bg-emerald-500/15 text-emerald-300 border-emerald-400/35"
                      : "bg-rose-500/15 text-rose-300 border-rose-400/35"
                  }`}
                >
                  {po.status}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                <span className="font-mono text-slate-200" dir="ltr">
                  {po.total_amount} {po.currency}
                </span>
                <span>·</span>
                <span dir="ltr">{po.expiry_date}</span>
                <span>·</span>
                {po.goods_receipts.length > 0 ? (
                  po.goods_receipts.map((g) => (
                    <span
                      key={g.id}
                      className="rounded-md bg-sky-500/15 border border-sky-400/25 px-1.5 py-0.5 font-mono text-sky-300"
                    >
                      {g.grn_number}
                    </span>
                  ))
                ) : (
                  <span className="rounded-md bg-amber-500/15 border border-amber-400/25 px-1.5 py-0.5 text-amber-300">
                    {tr.noGrn}
                  </span>
                )}
              </div>

              <div className="space-y-2 pt-2 border-t border-white/10">
                {po.lines.map((ln) => {
                  const recPct = pct(ln.received_qty, ln.ordered_qty);
                  const billPct = pct(ln.billed_qty, ln.received_qty || ln.ordered_qty);
                  return (
                    <div
                      key={ln.id}
                      className="card-3d-inset rounded-xl px-3 py-2.5 text-[11px] space-y-2"
                    >
                      <div className="flex justify-between gap-2">
                        <span className="font-semibold text-slate-100">
                          <span className="font-mono text-slate-400 me-1">{ln.item_code}</span>
                          {lang === "ar" ? ln.description_ar : ln.description_en}
                        </span>
                        <span className="font-mono text-slate-300 shrink-0" dir="ltr">
                          {tr.unitPrice}: {ln.unit_price}
                        </span>
                      </div>

                      <div className="space-y-1">
                        <div className="flex justify-between text-[10px] font-mono text-slate-400">
                          <span>
                            {tr.received}: <span className="text-sky-300">{ln.received_qty}</span> /{" "}
                            {ln.ordered_qty}
                          </span>
                          <span>
                            {tr.billed}: <span className="text-emerald-300">{ln.billed_qty}</span> ·{" "}
                            <span className="text-amber-300">
                              {tr.vatCat}: {ln.vat_category}
                            </span>
                          </span>
                        </div>
                        <div className="grid grid-cols-2 gap-1.5">
                          <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                            <div
                              className="h-full rounded-full bg-gradient-to-r from-sky-500 to-cyan-300 transition-all"
                              style={{ width: `${recPct}%` }}
                            />
                          </div>
                          <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                            <div
                              className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-teal-300 transition-all"
                              style={{ width: `${billPct}%` }}
                            />
                          </div>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="card-3d rounded-2xl overflow-hidden">
          {!isAdmin && (
            <div className="px-4 py-2.5 bg-slate-900/90 text-xs text-slate-300 border-b border-white/10">
              {tr.adminOnlyEdit}
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-white/10 text-slate-400">
                  <th className="px-4 py-3 text-start">{tr.colCode}</th>
                  <th className="px-4 py-3 text-start">{tr.colVendor}</th>
                  <th className="px-4 py-3 text-start">{tr.colTaxId}</th>
                  <th className="px-4 py-3 text-start">{tr.colIban}</th>
                  <th className="px-4 py-3 text-start">{tr.colStatus}</th>
                  {isAdmin && <th className="px-4 py-3 text-end">{tr.colAction}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {vendors.map((v) => {
                  const isEditing = editingVendorId === v.id;
                  return (
                    <tr key={v.id} className="hover:bg-white/[0.02] transition">
                      <td className="px-4 py-3 font-mono text-slate-300">{v.code}</td>
                      <td className="px-4 py-3 text-slate-100 font-medium">
                        {lang === "ar" ? v.name_ar : v.name_en}
                        <div className="text-[10px] text-slate-400 font-mono mt-0.5">
                          {v.country_code} · {v.currency}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-start font-mono text-slate-300">
                        <span dir="ltr" className="inline-block">
                          {v.tax_id}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-start font-mono text-slate-300">
                        {isEditing ? (
                          <input
                            type="text"
                            dir="ltr"
                            value={editIban}
                            onChange={(e) => setEditIban(e.target.value)}
                            className="card-3d-inset w-60 rounded-lg px-2.5 py-1.5 text-xs text-slate-100"
                          />
                        ) : (
                          <span dir="ltr" className="inline-block">
                            {v.iban}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        {isEditing ? (
                          <select
                            value={editStatus}
                            onChange={(e) => setEditStatus(e.target.value)}
                            className="card-3d-inset rounded-lg px-2 py-1.5 text-xs text-slate-100"
                          >
                            <option value="APPROVED" className="bg-slate-950">
                              APPROVED
                            </option>
                            <option value="PENDING" className="bg-slate-950">
                              PENDING
                            </option>
                            <option value="BLOCKED" className="bg-slate-950">
                              BLOCKED
                            </option>
                          </select>
                        ) : (
                          <span
                            className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${
                              v.status === "APPROVED"
                                ? "bg-emerald-500/15 text-emerald-300 border-emerald-400/30"
                                : v.status === "PENDING"
                                  ? "bg-amber-500/15 text-amber-300 border-amber-400/30"
                                  : "bg-rose-500/15 text-rose-300 border-rose-400/30"
                            }`}
                          >
                            {v.status}
                          </span>
                        )}
                      </td>
                      {isAdmin && (
                        <td className="px-4 py-3 text-end">
                          {isEditing ? (
                            <div className="flex justify-end gap-1.5">
                              <button
                                type="button"
                                onClick={() => void saveVendorEdit(v.id)}
                                className="btn-3d btn-3d-emerald rounded-lg px-2.5 py-1 text-[11px]"
                              >
                                {tr.saveVendor}
                              </button>
                              <button
                                type="button"
                                onClick={() => setEditingVendorId(null)}
                                className="btn-3d btn-3d-slate rounded-lg px-2.5 py-1 text-[11px]"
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
                              className="btn-3d btn-3d-slate rounded-lg px-2.5 py-1 text-[11px]"
                            >
                              {tr.editVendor}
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
