import {
  BookOpenTextIcon,
  CheckCircleIcon,
  ClipboardTextIcon,
  ClockCounterClockwiseIcon,
  GlobeIcon,
  IconContext,
  InfoIcon,
  SignOutIcon,
  StampIcon,
  TrayArrowDownIcon,
  WarningCircleIcon,
  XIcon,
} from "@phosphor-icons/react";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import { Suspense, lazy, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { AuditView } from "./components/AuditView";
import { LedgerView } from "./components/LedgerView";
import { LoginView } from "./components/LoginView";
import { ReviewQueueView } from "./components/ReviewQueueView";
import { UploadView } from "./components/UploadView";
import { t } from "./i18n";
import type { Lang, User } from "./types";

const IntroView = lazy(() => import("./components/IntroView"));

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

  // Support deep links from n8n review emails & Slack: /?doc=12
  const [deepLinkDocId, setDeepLinkDocId] = useState<number | null>(() => {
    const raw = new URLSearchParams(window.location.search).get("doc");
    const parsed = raw ? Number(raw) : NaN;
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  });
  const [tab, setTab] = useState<Tab>(() => (deepLinkDocId ? "review" : "upload"));
  // Signed-out visitors see Intro first; deep links (/?doc=ID) and signed-in users skip it
  const [showIntro, setShowIntro] = useState<boolean>(() => !deepLinkDocId);

  // Real telemetry state from backend
  const [pendingCount, setPendingCount] = useState<number>(0);
  const [postedCount, setPostedCount] = useState<number>(0);
  const [allBalanced, setAllBalanced] = useState<boolean>(true);
  const [telemetryLoaded, setTelemetryLoaded] = useState<boolean>(false);

  // Small VAT info popover
  const [vatOpen, setVatOpen] = useState(false);
  const vatRef = useRef<HTMLDivElement | null>(null);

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
      setTelemetryLoaded(true);
    } catch {
      // Keep last known counts if refresh fails transiently
    }
  }

  useEffect(() => {
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    document.documentElement.lang = lang;
  }, [lang]);

  useEffect(() => {
    if (!vatOpen) return;
    function onPointerDown(e: MouseEvent) {
      if (vatRef.current && !vatRef.current.contains(e.target as Node)) {
        setVatOpen(false);
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setVatOpen(false);
    }
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [vatOpen]);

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
    setShowIntro(false);
  }

  const navItems: ReadonlyArray<{
    key: Tab;
    label: string;
    Icon: typeof TrayArrowDownIcon;
  }> = [
    { key: "upload", label: tr.navUpload, Icon: TrayArrowDownIcon },
    { key: "review", label: tr.navReview, Icon: ClipboardTextIcon },
    { key: "ledger", label: tr.navLedger, Icon: BookOpenTextIcon },
    { key: "audit", label: tr.navAudit, Icon: ClockCounterClockwiseIcon },
  ];

  if (checkingAuth) {
    return (
      <MotionConfig reducedMotion="user">
        <div
          dir={lang === "ar" ? "rtl" : "ltr"}
          className="min-h-screen flex flex-col items-center justify-center gap-3"
          style={{ backgroundColor: "var(--bg)", color: "var(--ink-muted)" }}
        >
          <StampIcon size={28} weight="duotone" color="var(--cobalt)" />
          <p className="text-[15px]">{tr.loadingApp}</p>
        </div>
      </MotionConfig>
    );
  }

  if (!token || !user) {
    if (showIntro) {
      return (
        <MotionConfig reducedMotion="user">
          <IconContext.Provider value={{ weight: "regular" }}>
            <Suspense
              fallback={
                <div
                  dir={lang === "ar" ? "rtl" : "ltr"}
                  className="min-h-screen flex flex-col items-center justify-center gap-3"
                  style={{ backgroundColor: "var(--bg)", color: "var(--ink-muted)" }}
                >
                  <StampIcon size={28} weight="duotone" color="var(--cobalt)" />
                  <p className="text-[15px]">{tr.loadingApp}</p>
                </div>
              }
            >
              <IntroView
                lang={lang}
                onToggleLang={toggleLang}
                onOpenDesk={() => setShowIntro(false)}
              />
            </Suspense>
          </IconContext.Provider>
        </MotionConfig>
      );
    }

    return (
      <MotionConfig reducedMotion="user">
        <IconContext.Provider value={{ weight: "regular" }}>
          <LoginView
            lang={lang}
            onToggleLang={toggleLang}
            onLoginSuccess={handleLoginSuccess}
            onBackToIntro={() => setShowIntro(true)}
          />
        </IconContext.Provider>
      </MotionConfig>
    );
  }

  const waitingSentence =
    pendingCount === 0
      ? tr.waitingNone
      : pendingCount === 1
        ? tr.waitingSingular
        : tr.waitingPlural;

  return (
    <MotionConfig reducedMotion="user">
      <IconContext.Provider value={{ weight: "regular" }}>
        <div
          dir={lang === "ar" ? "rtl" : "ltr"}
          className="min-h-screen flex flex-col md:flex-row"
          style={{ backgroundColor: "var(--bg)", color: "var(--ink)" }}
        >
          {/* Slim Desktop Sidebar (auto-flips to right edge in Arabic RTL) */}
          <aside
            aria-label="Primary navigation"
            className="hidden md:flex md:flex-col md:w-60 md:shrink-0 md:sticky md:top-0 md:h-screen border-e"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border)",
            }}
          >
            {/* Brand mark */}
            <div className="px-5 pt-6 pb-5 flex items-center gap-3">
              <div
                className="h-9 w-9 rounded-lg flex items-center justify-center shrink-0 font-heading font-bold text-base text-white"
                style={{ backgroundColor: "var(--cobalt)" }}
                aria-hidden="true"
              >
                قَ
              </div>
              <div className="min-w-0 leading-tight">
                <div className="font-heading font-bold text-[16px] truncate" style={{ color: "var(--ink)" }}>
                  {tr.brand}
                </div>
                <div className="text-[13px]" style={{ color: "var(--ink-subtle)" }}>
                  {tr.brandAr}
                </div>
              </div>
            </div>

            {/* Primary Nav */}
            <nav className="flex-1 px-3 space-y-1">
              {navItems.map(({ key, label, Icon }) => {
                const active = tab === key;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setTab(key)}
                    aria-current={active ? "page" : undefined}
                    className="w-full flex items-center justify-between gap-2.5 px-3 py-2.5 rounded-lg text-[15px] font-medium transition-colors text-start cursor-pointer"
                    style={
                      active
                        ? {
                            backgroundColor: "var(--cobalt-soft)",
                            color: "var(--cobalt)",
                            fontWeight: 600,
                          }
                        : {
                            color: "var(--ink-muted)",
                          }
                    }
                  >
                    <span className="flex items-center gap-2.5 min-w-0">
                      <Icon size={20} weight={active ? "fill" : "regular"} />
                      <span className="truncate">{label}</span>
                    </span>
                    {key === "review" && pendingCount > 0 && (
                      <AnimatePresence mode="popLayout" initial={false}>
                        <motion.span
                          key={pendingCount}
                          initial={{ y: -8, opacity: 0 }}
                          animate={{ y: 0, opacity: 1 }}
                          exit={{ y: 8, opacity: 0 }}
                          transition={{ duration: 0.18, ease: "easeOut" }}
                          className="tabular-nums rounded-md px-2 py-0.5 text-[13px] font-semibold inline-block"
                          style={{
                            backgroundColor: "var(--yellow)",
                            color: "var(--ink)",
                          }}
                        >
                          {pendingCount}
                        </motion.span>
                      </AnimatePresence>
                    )}
                  </button>
                );
              })}
            </nav>

            {/* Bottom controls: Language, User, Sign out */}
            <div
              className="p-3 border-t space-y-2"
              style={{ borderColor: "var(--border)" }}
            >
              <button
                type="button"
                onClick={toggleLang}
                className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[14px] font-medium transition-colors cursor-pointer hover:bg-[#EDF2FD]"
                style={{ color: "var(--ink)" }}
              >
                <GlobeIcon size={18} color="var(--cobalt)" />
                <span>{tr.switchLang}</span>
              </button>

              <div
                className="px-3 py-2 rounded-lg"
                style={{ backgroundColor: "var(--surface-subtle)" }}
              >
                <div className="text-[14px] font-semibold truncate" style={{ color: "var(--ink)" }}>
                  {user.full_name}
                </div>
                <div className="text-[13px]" style={{ color: "var(--ink-muted)" }}>
                  {user.role === "admin" ? tr.roleAdmin : tr.roleReviewer}
                </div>
              </div>

              <button
                type="button"
                onClick={handleSignOut}
                className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[14px] font-medium transition-colors cursor-pointer hover:bg-[#FDECEC]"
                style={{ color: "var(--ink-muted)" }}
              >
                <SignOutIcon size={18} />
                <span>{tr.signOut}</span>
              </button>
            </div>
          </aside>

          {/* Mobile Top Bar (< md) */}
          <header
            className="md:hidden sticky top-0 z-30 flex items-center justify-between gap-2 px-4 h-14 border-b"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border)",
            }}
          >
            <div className="flex items-center gap-2.5">
              <div
                className="h-8 w-8 rounded-md flex items-center justify-center font-heading font-bold text-sm text-white"
                style={{ backgroundColor: "var(--cobalt)" }}
                aria-hidden="true"
              >
                قَ
              </div>
              <span className="font-heading font-bold text-[15px]" style={{ color: "var(--ink)" }}>
                {tr.brand}
              </span>
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={toggleLang}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-[14px] font-medium border cursor-pointer"
                style={{
                  borderColor: "var(--border)",
                  color: "var(--ink)",
                  backgroundColor: "var(--surface)",
                }}
              >
                <GlobeIcon size={16} color="var(--cobalt)" />
                <span>{tr.switchLang}</span>
              </button>
              <button
                type="button"
                onClick={handleSignOut}
                aria-label={tr.signOut}
                className="inline-flex items-center justify-center p-2 rounded-md border cursor-pointer"
                style={{
                  borderColor: "var(--border)",
                  color: "var(--ink-muted)",
                  backgroundColor: "var(--surface)",
                }}
              >
                <SignOutIcon size={18} />
              </button>
            </div>
          </header>

          {/* Main Desk Area */}
          <div className="flex-1 min-w-0 flex flex-col pb-20 md:pb-10">
            {/* Plain-Sentence Status Strip + Small VAT Rates Info Popover */}
            <div
              className="border-b px-4 sm:px-8 py-3.5"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
              }}
            >
              <div className="max-w-5xl mx-auto flex flex-wrap items-center justify-between gap-3">
                <p className="text-[15px] leading-relaxed" style={{ color: "var(--ink)" }}>
                  {telemetryLoaded ? (
                    <>
                      {pendingCount > 0 ? (
                        <>
                          {lang === "ar" && "لديك "}
                          <button
                            type="button"
                            onClick={() => setTab("review")}
                            className="tabular-nums font-heading font-semibold underline decoration-2 underline-offset-4 px-1 rounded cursor-pointer"
                            style={{
                              backgroundColor: "var(--yellow)",
                              color: "var(--ink)",
                              textDecorationColor: "var(--ink)",
                            }}
                          >
                            {pendingCount}
                          </button>{" "}
                          <span>{waitingSentence}</span>{" "}
                        </>
                      ) : (
                        <span>{waitingSentence} </span>
                      )}
                      {lang === "ar" ? (
                        <>
                          <span style={{ color: "var(--ink-muted)" }}>تم ترحيل </span>
                          <button
                            type="button"
                            onClick={() => setTab("ledger")}
                            className="tabular-nums font-heading font-semibold underline decoration-2 underline-offset-4 cursor-pointer"
                            style={{
                              color: "var(--green)",
                              textDecorationColor: "var(--green-border)",
                            }}
                          >
                            {postedCount}
                          </button>{" "}
                          <span style={{ color: "var(--ink-muted)" }}>قيداً حتى الآن.</span>
                        </>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => setTab("ledger")}
                            className="tabular-nums font-heading font-semibold underline decoration-2 underline-offset-4 cursor-pointer"
                            style={{
                              color: "var(--green)",
                              textDecorationColor: "var(--green-border)",
                            }}
                          >
                            {postedCount}
                          </button>{" "}
                          <span style={{ color: "var(--ink-muted)" }}>{tr.postedSoFar}</span>
                        </>
                      )}
                    </>
                  ) : (
                    <span style={{ color: "var(--ink-muted)" }}>{tr.loadingText}</span>
                  )}
                </p>

                <div className="flex items-center gap-3">
                  {/* Books balance quiet indicator */}
                  <button
                    type="button"
                    onClick={() => setTab("ledger")}
                    className="inline-flex items-center gap-1.5 text-[14px] font-medium cursor-pointer"
                    style={{ color: allBalanced ? "var(--green)" : "var(--red)" }}
                  >
                    {allBalanced ? (
                      <CheckCircleIcon size={17} weight="fill" />
                    ) : (
                      <WarningCircleIcon size={17} weight="fill" />
                    )}
                    <span>{allBalanced ? tr.booksBalance : tr.booksCheck}</span>
                  </button>

                  {/* VAT rates info popover */}
                  <div className="relative" ref={vatRef}>
                    <button
                      type="button"
                      onClick={() => setVatOpen((v) => !v)}
                      aria-expanded={vatOpen}
                      aria-haspopup="dialog"
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[14px] font-medium border cursor-pointer transition-colors"
                      style={{
                        borderColor: vatOpen ? "var(--cobalt)" : "var(--border)",
                        backgroundColor: vatOpen ? "var(--cobalt-soft)" : "var(--surface)",
                        color: vatOpen ? "var(--cobalt)" : "var(--ink-muted)",
                      }}
                    >
                      <InfoIcon size={16} />
                      <span>{tr.vatRatesBtn}</span>
                    </button>

                    <AnimatePresence>
                      {vatOpen && (
                        <motion.div
                          role="dialog"
                          aria-label={tr.vatPopoverTitle}
                          initial={{ opacity: 0, y: -4 }}
                          animate={{ opacity: 1, y: 0 }}
                          exit={{ opacity: 0, y: -4 }}
                          transition={{ duration: 0.16, ease: "easeOut" }}
                          className="absolute end-0 mt-2 w-72 rounded-xl border p-4 z-40"
                          style={{
                            backgroundColor: "var(--surface)",
                            borderColor: "var(--border-strong)",
                            boxShadow: "var(--shadow-popover)",
                          }}
                        >
                          <div className="flex items-center justify-between gap-2 mb-3">
                            <h3 className="font-heading font-semibold text-[15px]" style={{ color: "var(--ink)" }}>
                              {tr.vatPopoverTitle}
                            </h3>
                            <button
                              type="button"
                              onClick={() => setVatOpen(false)}
                              aria-label={tr.closePopover}
                              className="p-1 rounded cursor-pointer"
                              style={{ color: "var(--ink-muted)" }}
                            >
                              <XIcon size={16} />
                            </button>
                          </div>
                          <ul className="space-y-2.5 text-[14px]">
                            <li className="flex flex-col">
                              <span className="font-semibold" style={{ color: "var(--ink)" }}>
                                {tr.vatEg}
                              </span>
                              <span style={{ color: "var(--ink-muted)" }}>{tr.vatEgDetail}</span>
                            </li>
                            <li className="flex flex-col border-t pt-2" style={{ borderColor: "var(--border)" }}>
                              <span className="font-semibold" style={{ color: "var(--ink)" }}>
                                {tr.vatSa}
                              </span>
                              <span style={{ color: "var(--ink-muted)" }}>{tr.vatSaDetail}</span>
                            </li>
                            <li className="flex flex-col border-t pt-2" style={{ borderColor: "var(--border)" }}>
                              <span className="font-semibold" style={{ color: "var(--ink)" }}>
                                {tr.vatAe}
                              </span>
                              <span style={{ color: "var(--ink-muted)" }}>{tr.vatAeDetail}</span>
                            </li>
                          </ul>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>
                </div>
              </div>
            </div>

            {/* Active Page Content */}
            <main className="flex-1 px-4 sm:px-8 py-6 sm:py-8">
              <div className="max-w-5xl mx-auto">
                <AnimatePresence mode="wait">
                  <motion.div
                    key={tab}
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -4 }}
                    transition={{ duration: 0.18, ease: "easeOut" }}
                  >
                    {tab === "upload" && (
                      <UploadView
                        lang={lang}
                        token={token}
                        onOpenReviewDoc={(docId) => {
                          setDeepLinkDocId(docId);
                          setTab("review");
                        }}
                        onOpenLedger={() => setTab("ledger")}
                        onOpenHistory={() => setTab("audit")}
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
                  </motion.div>
                </AnimatePresence>
              </div>
            </main>
          </div>

          {/* Mobile Bottom Navigation Bar (< md) */}
          <nav
            aria-label="Mobile navigation"
            className="md:hidden fixed bottom-0 inset-x-0 z-30 border-t grid grid-cols-4 h-16"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border)",
            }}
          >
            {navItems.map(({ key, label, Icon }) => {
              const active = tab === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setTab(key)}
                  aria-current={active ? "page" : undefined}
                  className="relative flex flex-col items-center justify-center gap-0.5 text-[12px] font-medium cursor-pointer"
                  style={{ color: active ? "var(--cobalt)" : "var(--ink-muted)" }}
                >
                  <span className="relative">
                    <Icon size={21} weight={active ? "fill" : "regular"} />
                    {key === "review" && pendingCount > 0 && (
                      <span
                        className="tabular-nums absolute -top-1.5 -end-3 rounded-full px-1.5 text-[11px] font-bold leading-4"
                        style={{
                          backgroundColor: "var(--yellow)",
                          color: "var(--ink)",
                        }}
                      >
                        {pendingCount}
                      </span>
                    )}
                  </span>
                  <span className="truncate max-w-full px-1">{label}</span>
                </button>
              );
            })}
          </nav>
        </div>
      </IconContext.Provider>
    </MotionConfig>
  );
}
