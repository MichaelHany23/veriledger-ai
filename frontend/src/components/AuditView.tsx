import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { t } from "../i18n";
import type { AuditEvent, Lang } from "../types";

interface Props {
  lang: Lang;
  token: string;
}

function formatTimestamp(iso: string, lang: Lang): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString(lang === "ar" ? "ar-EG" : "en-GB", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

export function AuditView({ lang, token }: Props) {
  const tr = t(lang);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [corrFilter, setCorrFilter] = useState("");
  const [entityFilter, setEntityFilter] = useState("");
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

  return (
    <div className="space-y-4">
      <div className="card-3d rounded-2xl p-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-white">{tr.auditTitle}</h2>
          <p className="text-xs text-slate-400 mt-0.5">{tr.auditSubtitle}</p>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void load();
          }}
          className="flex flex-wrap items-center gap-2"
        >
          <input
            type="text"
            dir="ltr"
            value={corrFilter}
            onChange={(e) => setCorrFilter(e.target.value)}
            placeholder={tr.searchCorrelation}
            className="card-3d-inset rounded-xl px-3 py-2 text-xs text-slate-100"
          />
          <input
            type="text"
            dir="ltr"
            value={entityFilter}
            onChange={(e) => setEntityFilter(e.target.value)}
            placeholder={tr.searchEntity}
            className="card-3d-inset w-28 rounded-xl px-3 py-2 text-xs text-slate-100"
          />
          <button
            type="submit"
            className="btn-3d btn-3d-emerald rounded-xl px-3.5 py-2 text-xs"
          >
            {tr.refresh}
          </button>
        </form>
      </div>

      {error && (
        <div className="card-3d rounded-2xl border-rose-400/45 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="card-3d rounded-2xl overflow-hidden">
        {loading ? (
          <div className="p-10 text-center text-xs text-slate-400">{tr.loadingText}</div>
        ) : events.length === 0 ? (
          <div className="p-10 text-center text-xs text-slate-400">{tr.noAuditEvents}</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-white/10 text-slate-400">
                  <th className="px-4 py-3 text-start">{tr.colId}</th>
                  <th className="px-4 py-3 text-start">{tr.colTime}</th>
                  <th className="px-4 py-3 text-start">{tr.colActionAudit}</th>
                  <th className="px-4 py-3 text-start">{tr.colEntity}</th>
                  <th className="px-4 py-3 text-start">{tr.colActor}</th>
                  <th className="px-4 py-3 text-start">{tr.colCorr}</th>
                  <th className="px-4 py-3 text-start">{tr.colPayload}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {events.map((ev) => (
                  <tr key={ev.id} className="align-top hover:bg-white/[0.02] transition">
                    <td className="px-4 py-2.5 font-mono text-slate-400">#{ev.id}</td>
                    <td className="px-4 py-2.5 text-start font-mono text-[11px] text-slate-300 whitespace-nowrap">
                      <span dir="ltr" className="inline-block">
                        {formatTimestamp(ev.created_at, lang)}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`rounded-md border px-2 py-0.5 font-mono text-[11px] font-semibold whitespace-nowrap ${
                          ev.action.includes("FAILED") || ev.action.includes("REJECTED")
                            ? "bg-rose-500/15 border-rose-400/30 text-rose-300"
                            : ev.action.includes("RESUMED") || ev.action.includes("POSTED")
                              ? "bg-emerald-500/15 border-emerald-400/30 text-emerald-300"
                              : "bg-slate-800/80 border-white/10 text-sky-300"
                        }`}
                      >
                        {ev.action}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-300 whitespace-nowrap">
                      {ev.entity_type} #{ev.entity_id}
                    </td>
                    <td className="px-4 py-2.5 text-slate-300 whitespace-nowrap">
                      {ev.actor_role}
                      {ev.actor_user_id ? ` (#${ev.actor_user_id})` : ""}
                    </td>
                    <td className="px-4 py-2.5 text-start font-mono text-slate-400">
                      <span dir="ltr" className="inline-block">
                        {ev.correlation_id}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <pre
                        dir="ltr"
                        className="max-w-md overflow-x-auto text-[10px] font-mono text-slate-300 whitespace-pre-wrap"
                      >
                        {ev.payload ? JSON.stringify(ev.payload) : "—"}
                      </pre>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
