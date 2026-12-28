import { useEffect, useState } from "react";
import { api } from "./api";
import { AuditView } from "./components/AuditView";
import { LedgerView } from "./components/LedgerView";
import { LoginView } from "./components/LoginView";
import { ReviewQueueView } from "./components/ReviewQueueView";
import { TiltCard3D } from "./components/TiltCard3D";
import { UploadView } from "./components/UploadView";
import { VaultCube3D } from "./components/VaultCube3D";
import { t } from "./i18n";
import type { Lang, User } from "./types";

type Tab = "upload" | "review" | "ledger" | "audit";

const TOKEN_KEY = "veriledger_jwt";
const LANG_KEY = "veriledger_lang";

export default function App() {
  const [lang, setLang] = useState<Lang>(
    () => (localStorage.getItem(LANG_KEY) === "ar" ? "ar" : "en")
  );
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY));
  const [user, setUser] = useState<User | null>(null);
  const [checkingAuth, setCheckingAuth] = useState<boolean>(Boolean(token));

  // Support deep links from n8n review emails: /?doc=12
  const [deepLinkDocId, setDeepLinkDocId] = useState<number | null>(() => {
    const raw = new URLSearchParams(window.location.search).get("doc");
    const parsed = raw ? Number(raw) : NaN;
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  });
  const [tab, setTab] = useState<Tab>(() => (deepLinkDocId ? "review" : "upload"));

  // Telemetry state
  const [pendingCount, setPendingCount] = useState<number>(0);
  const [postedCount, setPostedCount] = useState<number>(0);
  const [allBalanced, setAllBalanced] = useState<boolean>(true);

  const tr = t(lang);

  function toggleLang() {
    const next: Lang = lang === "en" ? "ar" : "en";
    setLang(next);
    localStorage.setItem(LANG_KEY, next);
  }

  async function refreshTelemetry(authToken: string) {
    try {
      const [pending, ledger] = await Promise.all([
        api.listExceptions(authToken, "EXCEPTION_REVIEW"),
        api.getLedger(authToken),
      ]);
      setPendingCount(pending.length);
      setPostedCount(ledger.entry_count);
      setAllBalanced(ledger.all_balanced);
    } catch {
      // ignore transient telemetry refresh errors
    }
  }

  useEffect(() => {
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    document.documentElement.lang = lang;
  }, [lang]);

  useEffect(() => {
    if (!token) {
      setCheckingAuth(false);
      return;
    }
    let mounted = true;
    api
      .me(token)
      .then((u) => {
        if (mounted) {
          setUser(u);
          void refreshTelemetry(token);
        }
      })
      .catch(() => {
        if (mounted) {
          localStorage.removeItem(TOKEN_KEY);
          setToken(null);
          setUser(null);
        }
      })
      .finally(() => {
        if (mounted) setCheckingAuth(false);
      });
    return () => {
      mounted = false;
    };
  }, [token]);

  function handleLoginSuccess(newToken: string, loggedInUser: User) {
    localStorage.setItem(TOKEN_KEY, newToken);
    setToken(newToken);
    setUser(loggedInUser);
    void refreshTelemetry(newToken);
  }

  function handleSignOut() {
    localStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setUser(null);
  }

  if (checkingAuth) {
    return (
      <div className="spatial-canvas flex flex-col items-center justify-center gap-4 text-slate-300 text-sm">
        <VaultCube3D size="md" />
        <span>{tr.loadingApp}</span>
      </div>
    );
  }

  if (!token || !user) {
    return (
      <LoginView
        lang={lang}
        onToggleLang={toggleLang}
        onLoginSuccess={handleLoginSuccess}
      />
    );
  }

  return (
    <div dir={lang === "ar" ? "rtl" : "ltr"} className="spatial-canvas flex flex-col text-slate-100">
      <div className="perspective-grid" aria-hidden="true" />
      <div className="orb orb-emerald" aria-hidden="true" />
      <div className="orb orb-cyan" aria-hidden="true" />
      <div className="orb orb-amber" aria-hidden="true" />

      {/* Floating 3D Command Dock */}
      <header className="sticky top-0 z-30 px-4 sm:px-6 pt-3 pb-2">
        <div className="dock-3d max-w-[1440px] mx-auto rounded-2xl px-4 sm:px-5 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-4 sm:gap-6 min-w-0">
            <div className="flex items-center gap-2 shrink-0">
              <VaultCube3D size="sm" />
              <span className="font-bold tracking-tight text-sm sm:text-base text-white">
                {tr.brand}
              </span>
            </div>

            <nav className="flex items-center gap-1.5 overflow-x-auto py-1">
              {(
                [
                  ["upload", tr.navUpload],
                  ["review", tr.navReview],
                  ["ledger", tr.navLedger],
                  ["audit", tr.navAudit],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setTab(key)}
                  className={`rounded-xl px-3.5 py-1.5 text-xs font-semibold whitespace-nowrap transition flex items-center gap-1.5 ${
                    tab === key
                      ? "bg-gradient-to-b from-emerald-500/25 to-emerald-600/10 text-emerald-200 border border-emerald-400/45 shadow-[inset_0_1px_0_rgba(255,255,255,0.25),0_6px_16px_-6px_rgba(16,185,129,0.55)]"
                      : "text-slate-400 border border-transparent hover:text-slate-100 hover:bg-white/5"
                  }`}
                >
                  <span>{label}</span>
                  {key === "review" && pendingCount > 0 && (
                    <span className="rounded-full bg-amber-500/25 border border-amber-400/50 px-1.5 py-0.2 text-[10px] font-bold text-amber-200 shadow-[0_0_10px_rgba(245,158,11,0.35)]">
                      {pendingCount}
                    </span>
                  )}
                </button>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <div className="hidden lg:flex items-center gap-2 rounded-xl border border-white/10 bg-slate-950/60 px-3 py-1.5 text-xs">
              <span className="text-slate-200 font-medium">{user.full_name}</span>
              <span
                className={`rounded-md px-2 py-0.5 text-[10px] font-bold ${
                  user.role === "admin"
                    ? "bg-amber-500/20 text-amber-200 border border-amber-400/35"
                    : "bg-sky-500/20 text-sky-200 border border-sky-400/35"
                }`}
              >
                {user.role === "admin" ? tr.roleAdmin : tr.roleReviewer}
              </span>
            </div>

            <button
              type="button"
              onClick={toggleLang}
              className="btn-3d btn-3d-slate rounded-xl px-3 py-1.5 text-xs"
            >
              {tr.switchLang}
            </button>

            <button
              type="button"
              onClick={handleSignOut}
              className="rounded-xl border border-white/10 bg-slate-950/50 hover:border-rose-400/50 hover:bg-rose-500/10 hover:text-rose-200 px-3 py-1.5 text-xs font-medium text-slate-300 transition"
            >
              {tr.signOut}
            </button>
          </div>
        </div>
      </header>

      {/* Main Spatial Workspace */}
      <main className="relative z-10 flex-1 max-w-[1440px] w-full mx-auto px-4 sm:px-6 py-4 space-y-5">
        {/* 3D Control Tower Telemetry Strip */}
        <section className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
          <TiltCard3D maxTilt={4} className="card-3d card-3d-hover rounded-2xl px-4 py-3.5">
            <div className="flex items-center justify-between gap-2">
              <div>
                <div className="text-[11px] font-medium text-slate-400">{tr.kpiPending}</div>
                <div className="text-2xl font-extrabold font-mono text-amber-300 mt-0.5">
                  {pendingCount}
                </div>
              </div>
              <div className="h-9 w-9 rounded-xl border border-amber-400/35 bg-amber-500/15 flex items-center justify-center text-amber-300 font-bold text-sm">
                !
              </div>
            </div>
          </TiltCard3D>

          <TiltCard3D maxTilt={4} className="card-3d card-3d-hover rounded-2xl px-4 py-3.5">
            <div className="flex items-center justify-between gap-2">
              <div>
                <div className="text-[11px] font-medium text-slate-400">{tr.kpiPosted}</div>
                <div className="text-2xl font-extrabold font-mono text-emerald-300 mt-0.5">
                  {postedCount}
                </div>
              </div>
              <div className="h-9 w-9 rounded-xl border border-emerald-400/35 bg-emerald-500/15 flex items-center justify-center text-emerald-300 font-bold text-sm">
                ✓
              </div>
            </div>
          </TiltCard3D>

          <TiltCard3D maxTilt={4} className="card-3d card-3d-hover rounded-2xl px-4 py-3.5">
            <div className="flex items-center justify-between gap-2">
              <div>
                <div className="text-[11px] font-medium text-slate-400">{tr.kpiBalance}</div>
                <div
                  className={`text-lg font-extrabold font-mono mt-1 ${
                    allBalanced ? "text-emerald-300" : "text-rose-300"
                  }`}
                >
                  {allBalanced ? tr.kpiBalancedVal : tr.kpiImbalancedVal}
                </div>
              </div>
              <div
                className={`h-9 w-9 rounded-xl border flex items-center justify-center font-bold text-sm ${
                  allBalanced
                    ? "border-emerald-400/35 bg-emerald-500/15 text-emerald-300"
                    : "border-rose-400/35 bg-rose-500/15 text-rose-300"
                }`}
              >
                ⚖
              </div>
            </div>
          </TiltCard3D>

          <TiltCard3D maxTilt={4} className="card-3d card-3d-hover rounded-2xl px-4 py-3.5">
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-[11px] font-medium text-slate-400">{tr.kpiPolicy}</div>
                <div className="text-xs font-bold font-mono text-sky-300 mt-1.5 truncate">
                  {tr.kpiPolicySub}
                </div>
              </div>
              <div className="h-9 w-9 shrink-0 rounded-xl border border-sky-400/35 bg-sky-500/15 flex items-center justify-center text-sky-300 font-bold text-xs">
                VAT
              </div>
            </div>
          </TiltCard3D>
        </section>

        {/* Active View */}
        {tab === "upload" && (
          <UploadView
            lang={lang}
            token={token}
            onOpenReviewDoc={(docId) => {
              setDeepLinkDocId(docId);
              setTab("review");
            }}
            onOpenLedger={() => setTab("ledger")}
            onIngestComplete={() => void refreshTelemetry(token)}
          />
        )}
        {tab === "review" && (
          <ReviewQueueView
            lang={lang}
            token={token}
            user={user}
            initialDocId={deepLinkDocId}
            onConsumeDeepLink={() => setDeepLinkDocId(null)}
            onQueueChanged={() => void refreshTelemetry(token)}
          />
        )}
        {tab === "ledger" && (
          <LedgerView
            lang={lang}
            token={token}
            user={user}
            onLedgerChanged={() => void refreshTelemetry(token)}
          />
        )}
        {tab === "audit" && <AuditView lang={lang} token={token} />}
      </main>
    </div>
  );
}
