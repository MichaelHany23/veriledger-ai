import {
  ArrowCounterClockwiseIcon,
  CaretDownIcon,
  CheckCircleIcon,
  CircleNotchIcon,
  InfoIcon,
  MagnifyingGlassIcon,
  XCircleIcon,
} from "@phosphor-icons/react";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../api";
import { t } from "../i18n";
import type { AuditEvent, Lang } from "../types";
import { formatDateTimeShort, friendlyEventLabel } from "../utils/plainCopy";

interface Props {
  lang: Lang;
  token: string;
}

export function AuditView({ lang, token }: Props) {
  const tr = t(lang);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [corrFilter, setCorrFilter] = useState("");
  const [entityFilter, setEntityFilter] = useState("");
  const [actionFilter, setActionFilter] = useState("ALL");
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getAuditEvents(token, {
        correlation_id: corrFilter.trim() || undefined,
        entity_id: entityFilter.trim() || undefined,
      });
      setEvents(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : tr.auditLoadError);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const distinctActions = useMemo(
    () => Array.from(new Set(events.map((e) => e.action))).sort(),
    [events]
  );

  const visibleEvents = useMemo(() => {
    if (actionFilter === "ALL") return events;
    return events.filter((e) => e.action === actionFilter);
  }, [events, actionFilter]);

  function eventBadge(action: string) {
    const label = friendlyEventLabel(action, lang);
    if (action.includes("FAILED") || action.includes("REJECTED")) {
      return (
        <span
          className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-0.5 text-[13px] font-semibold whitespace-nowrap"
          style={{ backgroundColor: "var(--red-soft)", color: "var(--red)" }}
        >
          <XCircleIcon size={14} weight="fill" />
          <span>{label}</span>
        </span>
      );
    }
    if (action.includes("POSTED") || action.includes("APPROVED") || action.includes("RESUMED")) {
      return (
        <span
          className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-0.5 text-[13px] font-semibold whitespace-nowrap"
          style={{ backgroundColor: "var(--green-soft)", color: "var(--green)" }}
        >
          <CheckCircleIcon size={14} weight="fill" />
          <span>{label}</span>
        </span>
      );
    }
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-0.5 text-[13px] font-semibold whitespace-nowrap"
        style={{ backgroundColor: "var(--cobalt-soft)", color: "var(--cobalt)" }}
      >
        <InfoIcon size={14} weight="fill" />
        <span>{label}</span>
      </span>
    );
  }

  function friendlyActor(role: string, userId: number | null | undefined): string {
    const r =
      role === "admin"
        ? tr.roleAdmin
        : role === "reviewer"
          ? tr.roleReviewer
          : role === "service"
            ? lang === "ar"
              ? "النظام الآلي"
              : "Automation"
            : role;
    return userId ? `${r} (#${userId})` : r;
  }

  function friendlyEntity(entityType: string, entityId: string): string {
    const en: Record<string, string> = {
      document: "Invoice",
      journal_entry: "Ledger entry",
      vendor: "Supplier",
    };
    const ar: Record<string, string> = {
      document: "فاتورة",
      journal_entry: "قيد محاسبي",
      vendor: "مورد",
    };
    const label = (lang === "ar" ? ar : en)[entityType] || entityType;
    return `${label} #${entityId}`;
  }

  return (
    <div className="space-y-6">
      {/* Header + Search & Filters */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="font-heading font-bold text-2xl sm:text-[28px] tracking-tight" style={{ color: "var(--ink)" }}>
            {tr.auditTitle}
          </h1>
          <p className="text-[15px]" style={{ color: "var(--ink-muted)" }}>
            {tr.auditSubtitle}
          </p>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void load();
          }}
          className="flex flex-wrap items-center gap-2"
        >
          <div className="relative">
            <MagnifyingGlassIcon
              size={16}
              color="var(--ink-subtle)"
              className="pointer-events-none absolute top-1/2 -translate-y-1/2 start-3"
            />
            <input
              type="text"
              dir="ltr"
              value={corrFilter}
              onChange={(e) => setCorrFilter(e.target.value)}
              placeholder={tr.searchCorrelation}
              className="rounded-lg border ps-9 pe-3 py-2 text-[14px] w-48"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border-strong)",
                color: "var(--ink)",
              }}
            />
          </div>

          <input
            type="text"
            dir="ltr"
            value={entityFilter}
            onChange={(e) => setEntityFilter(e.target.value)}
            placeholder={tr.searchEntity}
            className="rounded-lg border px-3 py-2 text-[14px] w-36"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border-strong)",
              color: "var(--ink)",
            }}
          />

          <select
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
            aria-label="Filter event type"
            className="rounded-lg border px-3 py-2 text-[14px]"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border-strong)",
              color: "var(--ink)",
            }}
          >
            <option value="ALL">{lang === "ar" ? "كل الأحداث" : "All events"}</option>
            {distinctActions.map((act) => (
              <option key={act} value={act}>
                {friendlyEventLabel(act, lang)}
              </option>
            ))}
          </select>

          <button
            type="submit"
            className="inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-[14px] font-semibold text-white cursor-pointer"
            style={{ backgroundColor: "var(--cobalt)" }}
          >
            <ArrowCounterClockwiseIcon size={15} weight="bold" />
            <span>{tr.refresh}</span>
          </button>
        </form>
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
            onClick={() => void load()}
            className="text-[14px] font-semibold cursor-pointer"
            style={{ color: "var(--red)" }}
          >
            {tr.recentRetry}
          </button>
        </div>
      )}

      {/* Clean Ruled History Table with Sticky Header */}
      <div className="desk-surface rounded-xl overflow-hidden">
        {loading ? (
          <div className="p-10 text-center text-[15px] flex items-center justify-center gap-2.5" style={{ color: "var(--ink-muted)" }}>
            <CircleNotchIcon size={20} className="animate-spin" color="var(--cobalt)" />
            <span>{tr.loadingText}</span>
          </div>
        ) : visibleEvents.length === 0 ? (
          <div className="p-10 text-center text-[15px]" style={{ color: "var(--ink-muted)" }}>
            {tr.noAuditEvents}
          </div>
        ) : (
          <div className="overflow-x-auto max-h-[72vh] overflow-y-auto">
            <table className="w-full text-[15px] border-collapse">
              <thead
                className="sticky top-0 z-10"
                style={{ backgroundColor: "var(--surface-subtle)" }}
              >
                <tr
                  className="border-b text-[13px] font-heading font-semibold"
                  style={{ borderColor: "var(--border)", color: "var(--ink-muted)" }}
                >
                  <th className="px-4 py-3 text-start">{tr.colTime}</th>
                  <th className="px-4 py-3 text-start">{tr.colActionAudit}</th>
                  <th className="px-4 py-3 text-start">{tr.colEntity}</th>
                  <th className="px-4 py-3 text-start">{tr.colActor}</th>
                  <th className="px-4 py-3 text-end">{tr.detailsToggle}</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {visibleEvents.map((ev) => {
                  const open = expandedId === ev.id;
                  return (
                    <tr
                      key={ev.id}
                      className="align-top hover:bg-[#F5F8FF] transition-colors"
                      style={{ borderColor: "var(--border)" }}
                    >
                      <td
                        className="px-4 py-3 whitespace-nowrap tabular-nums text-[14px]"
                        style={{ color: "var(--ink-muted)" }}
                      >
                        {formatDateTimeShort(ev.created_at, lang)}
                      </td>
                      <td className="px-4 py-3">{eventBadge(ev.action)}</td>
                      <td className="px-4 py-3 whitespace-nowrap font-medium" style={{ color: "var(--ink)" }}>
                        {friendlyEntity(ev.entity_type, ev.entity_id)}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap" style={{ color: "var(--ink-muted)" }}>
                        {friendlyActor(ev.actor_role, ev.actor_user_id)}
                      </td>
                      <td className="px-4 py-3 text-end">
                        <button
                          type="button"
                          onClick={() => setExpandedId(open ? null : ev.id)}
                          aria-expanded={open}
                          className="inline-flex items-center gap-1 text-[14px] font-medium cursor-pointer"
                          style={{ color: "var(--cobalt)" }}
                        >
                          <span>{tr.detailsToggle}</span>
                          <CaretDownIcon
                            size={14}
                            className={`transition-transform duration-150 ${open ? "rotate-180" : ""}`}
                          />
                        </button>

                        {open && (
                          <div
                            className="mt-2.5 text-start rounded-lg border p-3 text-[13px] space-y-1.5"
                            style={{
                              backgroundColor: "var(--surface-subtle)",
                              borderColor: "var(--border)",
                              color: "var(--ink)",
                            }}
                          >
                            <div className="flex flex-wrap justify-between gap-2">
                              <span style={{ color: "var(--ink-muted)" }}>{tr.colCorr}</span>
                              <span dir="ltr">{ev.correlation_id}</span>
                            </div>
                            <div className="flex flex-wrap justify-between gap-2">
                              <span style={{ color: "var(--ink-muted)" }}>
                                {lang === "ar" ? "رمز الحدث" : "Event code"}
                              </span>
                              <span dir="ltr">{ev.action}</span>
                            </div>
                            {ev.payload && (
                              <pre
                                dir="ltr"
                                className="mt-1 max-w-md overflow-x-auto rounded border p-2 text-[12px] whitespace-pre-wrap"
                                style={{
                                  backgroundColor: "var(--surface)",
                                  borderColor: "var(--border)",
                                  color: "var(--ink-muted)",
                                }}
                              >
                                {JSON.stringify(ev.payload, null, 2)}
                              </pre>
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
