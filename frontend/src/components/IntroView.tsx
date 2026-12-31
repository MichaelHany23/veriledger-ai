import {
  ArrowLeftIcon,
  ArrowRightIcon,
  BookOpenTextIcon,
  CheckCircleIcon,
  ClipboardTextIcon,
  ClockCounterClockwiseIcon,
  CpuIcon,
  FilePdfIcon,
  GlobeIcon,
  ScalesIcon,
  ShieldCheckIcon,
  StampIcon,
  TrayArrowDownIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react";
import {
  AnimatePresence,
  motion,
  useMotionValue,
  useReducedMotion,
  useSpring,
} from "framer-motion";
import { useEffect, useRef, useState, type PointerEvent } from "react";
import { t } from "../i18n";
import type { Lang } from "../types";

interface Props {
  lang: Lang;
  onToggleLang: () => void;
  onOpenDesk: () => void;
}

type OutcomeMode = "clean" | "iban";
type ScreenKey = "upload" | "review_en" | "review_ar" | "ledger" | "audit";

const SAMPLE_INVOICE = {
  invoiceNo: "EG-2026-0418",
  taxId: "300-482-910",
  poNo: "PO-EG-2026-0101",
  grnNo: "GRN-EG-2026-0092",
  masterIban: "EG380019000500000000263180002",
  changedIban: "EG380019000500000000263189999",
  net: "20,000.00 EGP",
  vat: "2,800.00 EGP",
  total: "22,800.00 EGP",
} as const;

export default function IntroView({ lang, onToggleLang, onOpenDesk }: Props) {
  const tr = t(lang);
  const isRtl = lang === "ar";
  const dirSign = isRtl ? -1 : 1;
  const prefersReducedMotion = useReducedMotion() ?? false;

  const [outcome, setOutcome] = useState<OutcomeMode>("clean");
  const [activeStage, setActiveStage] = useState<number>(0);
  const [scrollDirection, setScrollDirection] = useState<1 | -1>(1);
  const [activeScreen, setActiveScreen] = useState<ScreenKey>("upload");

  const stepRowRefs = useRef<Array<HTMLDivElement | null>>([null, null, null, null]);
  const activeStageRef = useRef<number>(0);

  // Hero 3D sheet pointer tilt (transform only, disabled on reduced motion)
  const rawRotateX = useMotionValue(0);
  const rawRotateY = useMotionValue(0);
  const rotateX = useSpring(rawRotateX, { stiffness: 180, damping: 22 });
  const rotateY = useSpring(rawRotateY, { stiffness: 180, damping: 22 });

  function handleHeroPointerMove(e: PointerEvent<HTMLDivElement>) {
    if (prefersReducedMotion || e.pointerType !== "mouse") return;
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const nx = (e.clientX - rect.left) / rect.width - 0.5;
    const ny = (e.clientY - rect.top) / rect.height - 0.5;
    rawRotateX.set(-ny * 10);
    rawRotateY.set(nx * 12 * dirSign);
  }

  function handleHeroPointerLeave() {
    rawRotateX.set(0);
    rawRotateY.set(0);
  }

  // Activate whichever desktop step row is closest to the viewport focal line as the user scrolls/drags
  useEffect(() => {
    if (prefersReducedMotion) return;

    let rafId = 0;

    const updateActiveStepFromScroll = () => {
      rafId = 0;
      const focalY = window.innerHeight * 0.48;
      let closestIdx = activeStageRef.current;
      let bestDistance = Number.POSITIVE_INFINITY;

      for (let i = 0; i < stepRowRefs.current.length; i++) {
        const el = stepRowRefs.current[i];
        if (!el || el.offsetParent === null) continue;
        const rect = el.getBoundingClientRect();
        const centerY = rect.top + rect.height / 2;
        const distance = Math.abs(centerY - focalY);
        if (distance < bestDistance) {
          bestDistance = distance;
          closestIdx = i;
        }
      }

      if (closestIdx !== activeStageRef.current) {
        setScrollDirection(closestIdx > activeStageRef.current ? 1 : -1);
        activeStageRef.current = closestIdx;
        setActiveStage(closestIdx);
      }
    };

    const onScroll = () => {
      if (rafId === 0) {
        rafId = window.requestAnimationFrame(updateActiveStepFromScroll);
      }
    };

    updateActiveStepFromScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      if (rafId !== 0) window.cancelAnimationFrame(rafId);
    };
  }, [prefersReducedMotion]);

  function handleSelectStep(idx: number) {
    if (idx !== activeStageRef.current) {
      setScrollDirection(idx > activeStageRef.current ? 1 : -1);
      activeStageRef.current = idx;
      setActiveStage(idx);
    }
    const row = stepRowRefs.current[idx];
    if (row) {
      row.scrollIntoView({
        behavior: prefersReducedMotion ? "auto" : "smooth",
        block: "center",
      });
    }
  }

  const ForwardArrow = isRtl ? ArrowLeftIcon : ArrowRightIcon;

  const activeIban =
    outcome === "clean" ? SAMPLE_INVOICE.masterIban : SAMPLE_INVOICE.changedIban;

  const storySteps = [
    {
      index: 0,
      title: tr.introStage1Title,
      body: tr.introStage1Body,
      Icon: TrayArrowDownIcon,
    },
    {
      index: 1,
      title: tr.introStage2Title,
      body: tr.introStage2Body,
      Icon: ClipboardTextIcon,
    },
    {
      index: 2,
      title: tr.introStage3Title,
      body: tr.introStage3Body,
      Icon: ScalesIcon,
    },
    {
      index: 3,
      title: tr.introStage4Title,
      body: outcome === "clean" ? tr.introStage4BodyClean : tr.introStage4BodyIban,
      Icon: StampIcon,
    },
  ] as const;

  const benchmarkRows = [
    {
      key: "A",
      setup: tr.introResultsRowA,
      falseApprovals: "71/200 (35.5%)",
      cleanApproved: "82/100 (82.0%)",
      note: tr.introResultsRowANote,
      isZeroFalse: false,
    },
    {
      key: "B",
      setup: tr.introResultsRowB,
      falseApprovals: "16/200 (8.0%)",
      cleanApproved: "83/100 (83.0%)",
      note: tr.introResultsRowBNote,
      isZeroFalse: false,
    },
    {
      key: "C",
      setup: tr.introResultsRowC,
      falseApprovals: "0/200 (0.0%)",
      cleanApproved: "50/100 (50.0%)",
      note: tr.introResultsRowCNote,
      isZeroFalse: true,
    },
    {
      key: "D",
      setup: tr.introResultsRowD,
      falseApprovals: "0/200 (0.0%)",
      cleanApproved: "53/100 (53.0%)",
      note: tr.introResultsRowDNote,
      isZeroFalse: true,
    },
  ] as const;

  const featureCards = [
    {
      key: "bilingual",
      title: tr.introFeat1Title,
      body: tr.introFeat1Body,
      Icon: GlobeIcon,
      accent: "var(--cobalt)",
      accentBg: "var(--cobalt-soft)",
    },
    {
      key: "review",
      title: tr.introFeat2Title,
      body: tr.introFeat2Body,
      Icon: ClipboardTextIcon,
      accent: "var(--ink)",
      accentBg: "var(--yellow)",
    },
    {
      key: "ledger",
      title: tr.introFeat3Title,
      body: tr.introFeat3Body,
      Icon: BookOpenTextIcon,
      accent: "var(--green)",
      accentBg: "var(--green-soft)",
    },
    {
      key: "audit",
      title: tr.introFeat4Title,
      body: tr.introFeat4Body,
      Icon: ClockCounterClockwiseIcon,
      accent: "var(--cobalt)",
      accentBg: "var(--cobalt-soft)",
    },
    {
      key: "local",
      title: tr.introFeat5Title,
      body: tr.introFeat5Body,
      Icon: CpuIcon,
      accent: "var(--green)",
      accentBg: "var(--green-soft)",
    },
  ] as const;

  const screens: ReadonlyArray<{
    key: ScreenKey;
    label: string;
    desc: string;
    src: string;
  }> = [
    {
      key: "upload",
      label: tr.introScreenUpload,
      desc: tr.introScreenUploadDesc,
      src: "/screenshots/00_upload_desk.png",
    },
    {
      key: "review_en",
      label: tr.introScreenReviewEn,
      desc: tr.introScreenReviewEnDesc,
      src: "/screenshots/02_review_queue_en.png",
    },
    {
      key: "review_ar",
      label: tr.introScreenReviewAr,
      desc: tr.introScreenReviewArDesc,
      src: "/screenshots/03_review_queue_ar_rtl.png",
    },
    {
      key: "ledger",
      label: tr.introScreenLedger,
      desc: tr.introScreenLedgerDesc,
      src: "/screenshots/04_ledger.png",
    },
    {
      key: "audit",
      label: tr.introScreenAudit,
      desc: tr.introScreenAuditDesc,
      src: "/screenshots/05_audit.png",
    },
  ];

  const currentScreen = screens.find((s) => s.key === activeScreen) ?? screens[0];

  function renderStageVisual(stageIdx: number) {
    if (stageIdx === 0) {
      return (
        <div className="desk-tray-well rounded-xl p-5 flex flex-col items-center text-center gap-3">
          <motion.div
            initial={prefersReducedMotion ? false : { y: -22, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            transition={{ duration: 0.3, ease: "easeOut" }}
            className="ruled-sheet w-full max-w-md rounded-xl p-4 text-start space-y-2"
          >
            <div className="flex items-center justify-between gap-2">
              <span
                className="inline-flex items-center gap-2 font-heading font-semibold text-[14px] min-w-0"
                style={{ color: "var(--ink)" }}
              >
                <FilePdfIcon size={18} weight="fill" color="var(--cobalt)" className="shrink-0" />
                <span dir="ltr" className="truncate">
                  nile_pumps_EG-2026-0418.pdf
                </span>
              </span>
              <span
                className="rounded px-2 py-0.5 text-[12px] font-semibold shrink-0"
                style={{ backgroundColor: "var(--green-soft)", color: "var(--green)" }}
              >
                PDF
              </span>
            </div>
            <div className="text-[13px] tabular-nums" style={{ color: "var(--ink-muted)" }}>
              {tr.introStage1Meta}
            </div>
          </motion.div>
          <div className="inline-flex items-center gap-2 text-[14px] font-medium" style={{ color: "var(--cobalt)" }}>
            <TrayArrowDownIcon size={18} weight="bold" />
            <span>{tr.introStage1Title}</span>
          </div>
        </div>
      );
    }

    if (stageIdx === 1) {
      const readerRows = [
        { label: tr.introHeroInvoiceLabel, a: SAMPLE_INVOICE.invoiceNo, b: SAMPLE_INVOICE.invoiceNo },
        { label: tr.introHeroPoLabel, a: SAMPLE_INVOICE.poNo, b: SAMPLE_INVOICE.poNo },
        {
          label: tr.introHeroIbanLabel,
          a: `…${activeIban.slice(-8)}`,
          b: `…${activeIban.slice(-8)}`,
          highlight: outcome === "iban",
        },
        { label: tr.introHeroTotalLabel, a: SAMPLE_INVOICE.total, b: SAMPLE_INVOICE.total },
      ];
      return (
        <div className="ruled-sheet rounded-xl overflow-hidden">
          <div
            className="grid grid-cols-12 px-4 py-2.5 text-[13px] font-heading font-semibold border-b"
            style={{
              backgroundColor: "var(--surface-subtle)",
              borderColor: "var(--border)",
              color: "var(--ink-muted)",
            }}
          >
            <span className="col-span-4">{tr.introStage2ColField}</span>
            <span className="col-span-4">{tr.introStage2ColA}</span>
            <span className="col-span-4">{tr.introStage2ColB}</span>
          </div>
          <div className="divide-y" style={{ borderColor: "var(--border)" }}>
            {readerRows.map((row, i) => (
              <motion.div
                key={`${row.label}-${outcome}`}
                initial={prefersReducedMotion ? false : { x: 18 * dirSign, opacity: 0 }}
                animate={{ x: 0, opacity: 1 }}
                transition={{ duration: 0.24, delay: prefersReducedMotion ? 0 : i * 0.06, ease: "easeOut" }}
                className="grid grid-cols-12 items-center px-4 py-2.5 text-[14px] gap-2"
                style={{
                  backgroundColor: row.highlight ? "var(--yellow-soft)" : "var(--surface)",
                }}
              >
                <span className="col-span-4 font-medium" style={{ color: "var(--ink)" }}>
                  {row.label}
                </span>
                <span dir="ltr" className="col-span-4 tabular-nums text-start truncate" style={{ color: "var(--ink)" }}>
                  {row.a}
                </span>
                <span className="col-span-4 flex items-center justify-between gap-1 min-w-0">
                  <span dir="ltr" className="tabular-nums truncate" style={{ color: "var(--ink)" }}>
                    {row.b}
                  </span>
                  <CheckCircleIcon size={16} weight="fill" color="var(--green)" className="shrink-0" />
                </span>
              </motion.div>
            ))}
          </div>
          <div
            className="px-4 py-2 text-[13px] flex items-center gap-1.5 border-t"
            style={{
              backgroundColor: "var(--green-soft)",
              borderColor: "var(--green-border)",
              color: "var(--green)",
            }}
          >
            <CheckCircleIcon size={16} weight="fill" />
            <span className="font-semibold">{tr.introStage2Match}</span>
          </div>
        </div>
      );
    }

    if (stageIdx === 2) {
      const checks = [
        { label: tr.introStage3RuleVendor, ok: true },
        { label: tr.introStage3RuleMath, ok: true },
        { label: tr.introStage3RuleMatch, ok: true },
        {
          label: outcome === "clean" ? tr.introStage3RuleBankOk : tr.introStage3RuleBankBad,
          ok: outcome === "clean",
        },
      ];
      return (
        <div className="ruled-sheet rounded-xl p-4 sm:p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b" style={{ borderColor: "var(--border)" }}>
            <span className="font-heading font-semibold text-[15px]" style={{ color: "var(--ink)" }}>
              {tr.introHeroSupplier}
            </span>
            <span dir="ltr" className="tabular-nums text-[13px] font-medium" style={{ color: "var(--ink-muted)" }}>
              {SAMPLE_INVOICE.poNo} · {SAMPLE_INVOICE.grnNo}
            </span>
          </div>

          <ul className="space-y-2.5">
            {checks.map((item, i) => (
              <motion.li
                key={`${item.label}-${outcome}`}
                initial={prefersReducedMotion ? false : { x: 14 * dirSign, opacity: 0 }}
                animate={{ x: 0, opacity: 1 }}
                transition={{ duration: 0.22, delay: prefersReducedMotion ? 0 : i * 0.055, ease: "easeOut" }}
                className="flex items-start gap-2.5 rounded-lg px-3 py-2 text-[14px]"
                style={
                  item.ok
                    ? { backgroundColor: "var(--surface-subtle)", color: "var(--ink)" }
                    : {
                        backgroundColor: "var(--yellow)",
                        color: "var(--ink)",
                        fontWeight: 600,
                      }
                }
              >
                {item.ok ? (
                  <CheckCircleIcon size={18} weight="fill" color="var(--green)" className="mt-0.5 shrink-0" />
                ) : (
                  <WarningCircleIcon size={18} weight="fill" color="var(--red)" className="mt-0.5 shrink-0" />
                )}
                <span>{item.label}</span>
              </motion.li>
            ))}
          </ul>

          {outcome === "iban" && (
            <motion.div
              key="iban-mismatch-box"
              initial={prefersReducedMotion ? false : { y: 8, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              transition={{ duration: 0.22, delay: prefersReducedMotion ? 0 : 0.16, ease: "easeOut" }}
              className="rounded-lg border p-3 text-[13px] space-y-1.5"
              style={{
                backgroundColor: "var(--red-soft)",
                borderColor: "var(--red-border)",
                color: "var(--ink)",
              }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span style={{ color: "var(--ink-muted)" }}>{tr.introStage3MasterIban}:</span>
                <span dir="ltr" className="tabular-nums font-semibold break-all">
                  {SAMPLE_INVOICE.masterIban}
                </span>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span style={{ color: "var(--red)", fontWeight: 600 }}>{tr.introStage3InvoiceIban}:</span>
                <span
                  dir="ltr"
                  className="tabular-nums font-bold px-1.5 py-0.5 rounded break-all"
                  style={{ backgroundColor: "var(--yellow)", color: "var(--ink)" }}
                >
                  {SAMPLE_INVOICE.changedIban}
                </span>
              </div>
            </motion.div>
          )}
        </div>
      );
    }

    // Stage 3: Rubber stamp outcome
    return (
      <div className="ruled-sheet rounded-xl p-5 sm:p-6 space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="font-heading font-bold text-[16px]" style={{ color: "var(--ink)" }}>
              {tr.introHeroSupplier}
            </div>
            <div dir="ltr" className="tabular-nums text-[14px]" style={{ color: "var(--ink-muted)" }}>
              {SAMPLE_INVOICE.invoiceNo} · {SAMPLE_INVOICE.total}
            </div>
          </div>

          <AnimatePresence mode="wait">
            <motion.div
              key={outcome}
              initial={
                prefersReducedMotion
                  ? false
                  : { scale: 1.4, opacity: 0, rotate: -10 * dirSign }
              }
              animate={{ scale: 1, opacity: 1, rotate: -3 * dirSign }}
              exit={{ opacity: 0, scale: 0.92 }}
              transition={{ duration: 0.34, ease: [0.22, 1, 0.36, 1] }}
              className="rubber-stamp text-[15px]"
              style={
                outcome === "clean"
                  ? {
                      color: "var(--green)",
                      backgroundColor: "var(--green-soft)",
                      borderColor: "var(--green)",
                    }
                  : {
                      color: "var(--ink)",
                      backgroundColor: "var(--yellow)",
                      borderColor: "var(--ink)",
                    }
              }
            >
              {outcome === "clean" ? (
                <CheckCircleIcon size={18} weight="fill" color="var(--green)" />
              ) : (
                <WarningCircleIcon size={18} weight="fill" color="var(--red)" />
              )}
              <span>
                {outcome === "clean" ? tr.introHeroStampApproved : tr.introHeroStampReview}
              </span>
            </motion.div>
          </AnimatePresence>
        </div>

        <div
          className="rounded-lg border px-4 py-3 text-[14px] tabular-nums"
          style={
            outcome === "clean"
              ? {
                  backgroundColor: "var(--green-soft)",
                  borderColor: "var(--green-border)",
                  color: "var(--ink)",
                }
              : {
                  backgroundColor: "var(--yellow-soft)",
                  borderColor: "var(--yellow-border)",
                  color: "var(--ink)",
                }
          }
        >
          {outcome === "clean" ? tr.introStage4LedgerPreview : tr.introStage4ReviewPreview}
        </div>
      </div>
    );
  }

  return (
    <div
      dir={isRtl ? "rtl" : "ltr"}
      className="min-h-screen flex flex-col"
      style={{ backgroundColor: "var(--bg)", color: "var(--ink)" }}
    >
      {/* Sticky Top Utility Bar with visible Skip to sign in */}
      <header
        className="sticky top-0 z-40 border-b"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border)",
        }}
      >
        <div className="max-w-6xl mx-auto px-3 sm:px-8 h-16 flex items-center justify-between gap-2 sm:gap-3">
          <div className="flex items-center gap-2 sm:gap-3 shrink-0">
            <div
              className="h-8 w-8 sm:h-9 sm:w-9 rounded-lg flex items-center justify-center font-heading font-bold text-sm sm:text-base text-white shrink-0"
              style={{ backgroundColor: "var(--cobalt)" }}
              aria-hidden="true"
            >
              قَ
            </div>
            <div className="leading-tight">
              <div className="font-heading font-bold text-[15px] sm:text-[16px] whitespace-nowrap" style={{ color: "var(--ink)" }}>
                {tr.brand}
              </div>
              <div className="hidden sm:block text-[13px]" style={{ color: "var(--ink-subtle)" }}>
                {tr.brandAr}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-3 shrink-0">
            <button
              type="button"
              onClick={onOpenDesk}
              className="text-[13px] sm:text-[14px] font-medium underline underline-offset-4 px-1.5 sm:px-2 py-1.5 rounded cursor-pointer whitespace-nowrap"
              style={{ color: "var(--cobalt)" }}
            >
              {tr.introSkipToSignIn}
            </button>

            <button
              type="button"
              onClick={onToggleLang}
              className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 sm:px-3 py-1.5 text-[13px] sm:text-[14px] font-medium cursor-pointer whitespace-nowrap"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border-strong)",
                color: "var(--ink)",
              }}
            >
              <GlobeIcon size={15} color="var(--cobalt)" />
              <span>{tr.switchLang}</span>
            </button>

            <button
              type="button"
              onClick={onOpenDesk}
              className="hidden sm:inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-[14px] font-semibold text-white cursor-pointer"
              style={{ backgroundColor: "var(--cobalt)" }}
            >
              <span>{tr.introOpenDesk}</span>
              <ForwardArrow size={16} weight="bold" />
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1">
        {/* SECTION 1: HERO WITH 3D TILTING INVOICE SHEET */}
        <section className="max-w-6xl mx-auto px-4 sm:px-8 pt-10 pb-14 sm:pt-16 sm:pb-20">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
            <div className="lg:col-span-6 space-y-6">
              <div
                className="inline-flex items-center gap-2 rounded-md px-3 py-1 text-[14px] font-semibold"
                style={{ backgroundColor: "var(--yellow)", color: "var(--ink)" }}
              >
                <ShieldCheckIcon size={17} weight="bold" />
                <span>{tr.introHeroEyebrow}</span>
              </div>

              <h1
                className="font-heading font-bold text-3xl sm:text-5xl tracking-tight leading-[1.14]"
                style={{ color: "var(--ink)" }}
              >
                {tr.introHeroTitle}
              </h1>

              <p className="text-[16px] sm:text-[17px] leading-relaxed" style={{ color: "var(--ink-muted)" }}>
                {tr.introHeroSubtitle}
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button
                  type="button"
                  onClick={onOpenDesk}
                  className="inline-flex items-center justify-center gap-2 rounded-lg px-5 py-3 text-[15px] font-semibold text-white cursor-pointer"
                  style={{ backgroundColor: "var(--cobalt)" }}
                >
                  <span>{tr.introOpenDesk}</span>
                  <ForwardArrow size={18} weight="bold" />
                </button>

                <a
                  href="#invoice-walkthrough"
                  className="inline-flex items-center justify-center gap-2 rounded-lg border px-4 py-3 text-[15px] font-semibold"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border-strong)",
                    color: "var(--ink)",
                  }}
                >
                  <span>{tr.introSeeStory}</span>
                </a>
              </div>

              <p className="text-[14px]" style={{ color: "var(--ink-subtle)" }}>
                {tr.introHeroNote}
              </p>
            </div>

            {/* 3D Desk Invoice Sheet */}
            <div className="lg:col-span-6">
              <div
                className="desk-stage-3d desk-tray-well rounded-2xl p-4 sm:p-6"
                onPointerMove={handleHeroPointerMove}
                onPointerLeave={handleHeroPointerLeave}
              >
                <motion.article
                  aria-label={tr.introHeroSheetTag}
                  className="desk-sheet-3d ruled-sheet rounded-xl p-5 sm:p-6 space-y-4"
                  style={
                    prefersReducedMotion
                      ? undefined
                      : {
                          rotateX,
                          rotateY,
                        }
                  }
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b" style={{ borderColor: "var(--border)" }}>
                    <div className="flex items-center gap-2">
                      <FilePdfIcon size={20} weight="fill" color="var(--cobalt)" />
                      <span className="text-[13px] font-medium" style={{ color: "var(--ink-subtle)" }}>
                        {tr.introHeroSheetTag}
                      </span>
                    </div>
                    <span
                      className="rubber-stamp text-[12px]"
                      style={{
                        color: "var(--green)",
                        backgroundColor: "var(--green-soft)",
                        borderColor: "var(--green)",
                        transform: `rotate(${-3 * dirSign}deg)`,
                      }}
                    >
                      <CheckCircleIcon size={14} weight="fill" color="var(--green)" />
                      <span>{tr.introHeroStampApproved}</span>
                    </span>
                  </div>

                  <div>
                    <div className="font-heading font-bold text-[17px]" style={{ color: "var(--ink)" }}>
                      {tr.introHeroSupplier}
                    </div>
                    <div className="text-[13px] tabular-nums mt-0.5" style={{ color: "var(--ink-muted)" }}>
                      {tr.introHeroTaxIdLabel}: <span dir="ltr">{SAMPLE_INVOICE.taxId}</span>
                    </div>
                  </div>

                  <dl className="grid grid-cols-2 gap-2.5 sm:gap-3 text-[13px] sm:text-[14px]">
                    <div className="rounded-lg p-2.5" style={{ backgroundColor: "var(--surface-subtle)" }}>
                      <dt className="text-[12px]" style={{ color: "var(--ink-subtle)" }}>
                        {tr.introHeroInvoiceLabel}
                      </dt>
                      <dd dir="ltr" className="tabular-nums font-semibold text-start whitespace-nowrap">
                        {SAMPLE_INVOICE.invoiceNo}
                      </dd>
                    </div>
                    <div className="rounded-lg p-2.5" style={{ backgroundColor: "var(--surface-subtle)" }}>
                      <dt className="text-[12px]" style={{ color: "var(--ink-subtle)" }}>
                        {tr.introHeroPoLabel}
                      </dt>
                      <dd dir="ltr" className="tabular-nums font-semibold text-start whitespace-nowrap">
                        {SAMPLE_INVOICE.poNo}
                      </dd>
                    </div>
                  </dl>

                  <div className="border-t border-b py-3 space-y-1.5 text-[14px]" style={{ borderColor: "var(--border)" }}>
                    <div className="flex items-center justify-between gap-2">
                      <span style={{ color: "var(--ink)" }}>{tr.introHeroLineItem}</span>
                      <span dir="ltr" className="tabular-nums font-semibold shrink-0">
                        {SAMPLE_INVOICE.net}
                      </span>
                    </div>
                    <div className="flex items-center justify-between gap-2" style={{ color: "var(--ink-muted)" }}>
                      <span>{tr.introHeroVatLabel}</span>
                      <span dir="ltr" className="tabular-nums shrink-0">
                        {SAMPLE_INVOICE.vat}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-2">
                    <span className="font-heading font-semibold text-[15px]" style={{ color: "var(--ink)" }}>
                      {tr.introHeroTotalLabel}
                    </span>
                    <span dir="ltr" className="font-heading font-bold text-[19px] tabular-nums" style={{ color: "var(--cobalt)" }}>
                      {SAMPLE_INVOICE.total}
                    </span>
                  </div>

                  <div className="pt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[12px]" style={{ color: "var(--ink-subtle)" }}>
                    <span>{tr.introHeroIbanLabel}:</span>
                    <span dir="ltr" className="tabular-nums break-all">
                      {SAMPLE_INVOICE.masterIban}
                    </span>
                  </div>
                </motion.article>

                {!prefersReducedMotion && (
                  <p className="hidden md:block text-center text-[13px] mt-3" style={{ color: "var(--ink-subtle)" }}>
                    {tr.introHeroTiltHint}
                  </p>
                )}
              </div>
            </div>
          </div>
        </section>

        {/* SECTION 2: SCROLL-ACTIVATED WALKTHROUGH — ILLUSTRATION APPEARS BESIDE THE ACTIVE STEP */}
        <section
          id="invoice-walkthrough"
          className="scroll-mt-20 border-t border-b py-14 sm:py-20"
          style={{
            backgroundColor: "var(--surface)",
            borderColor: "var(--border)",
          }}
        >
          <div className="max-w-6xl mx-auto px-4 sm:px-8 space-y-8">
            <div className="max-w-2xl space-y-2.5">
              <p className="font-heading font-semibold text-[14px]" style={{ color: "var(--cobalt)" }}>
                {tr.introStoryEyebrow}
              </p>
              <h2 className="font-heading font-bold text-2xl sm:text-3xl tracking-tight" style={{ color: "var(--ink)" }}>
                {tr.introStoryTitle}
              </h2>
              <p className="text-[15px] sm:text-[16px]" style={{ color: "var(--ink-muted)" }}>
                {tr.introStorySubtitle}
              </p>
            </div>

            {/* Sticky Outcome Toggle Bar (Clean invoice vs Changed IBAN) */}
            <div
              className="sticky top-16 z-30 py-3 -mx-4 px-4 sm:-mx-8 sm:px-8 border-b flex flex-wrap items-center justify-between gap-3"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
              }}
            >
              <div
                role="group"
                aria-label={tr.introStoryEyebrow}
                className="inline-flex rounded-xl p-1 border"
                style={{
                  backgroundColor: "var(--surface-subtle)",
                  borderColor: "var(--border-strong)",
                }}
              >
                <button
                  type="button"
                  aria-pressed={outcome === "clean"}
                  onClick={() => setOutcome("clean")}
                  className="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-[14px] font-semibold cursor-pointer"
                  style={
                    outcome === "clean"
                      ? {
                          backgroundColor: "var(--green)",
                          color: "#ffffff",
                        }
                      : {
                          color: "var(--ink-muted)",
                        }
                  }
                >
                  <CheckCircleIcon size={16} weight={outcome === "clean" ? "fill" : "regular"} />
                  <span>{tr.introOutcomeCleanBtn}</span>
                </button>
                <button
                  type="button"
                  aria-pressed={outcome === "iban"}
                  onClick={() => setOutcome("iban")}
                  className="inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-[14px] font-semibold cursor-pointer"
                  style={
                    outcome === "iban"
                      ? {
                          backgroundColor: "var(--yellow)",
                          color: "var(--ink)",
                        }
                      : {
                          color: "var(--ink-muted)",
                        }
                  }
                >
                  <WarningCircleIcon size={16} weight={outcome === "iban" ? "fill" : "regular"} />
                  <span>{tr.introOutcomeIbanBtn}</span>
                </button>
              </div>
              <p className="text-[13px] sm:text-[14px]" style={{ color: "var(--ink-muted)" }}>
                {outcome === "clean" ? tr.introOutcomeCleanCaption : tr.introOutcomeIbanCaption}
              </p>
            </div>

            {/* Desktop Scroll-Activated Rows: illustration appears ONLY beside the step currently scrolled to */}
            {!prefersReducedMotion && (
              <div className="hidden md:block space-y-12 py-4">
                {storySteps.map((step) => {
                  const isActive = activeStage === step.index;
                  const StepIcon = step.Icon;
                  const isFlagged = outcome === "iban" && step.index >= 2;
                  return (
                    <div
                      key={step.index}
                      ref={(el) => {
                        stepRowRefs.current[step.index] = el;
                      }}
                      data-step-row={step.index}
                      data-active={isActive ? "true" : "false"}
                      className="grid grid-cols-12 gap-8 items-center min-h-[21rem]"
                    >
                      {/* Step card (clickable or activated automatically by scrolling/dragging) */}
                      <motion.button
                        type="button"
                        onClick={() => handleSelectStep(step.index)}
                        aria-current={isActive ? "step" : undefined}
                        animate={{
                          opacity: isActive ? 1 : 0.56,
                          scale: isActive ? 1 : 0.985,
                        }}
                        transition={{ duration: 0.22, ease: "easeOut" }}
                        className="col-span-5 text-start rounded-2xl border p-6 space-y-3 cursor-pointer"
                        style={
                          isActive
                            ? {
                                backgroundColor: "var(--bg)",
                                borderColor: isFlagged ? "var(--yellow-border)" : "var(--cobalt)",
                                boxShadow: "var(--shadow-paper)",
                              }
                            : {
                                backgroundColor: "var(--surface)",
                                borderColor: "var(--border)",
                              }
                        }
                      >
                        <div className="flex items-center gap-2.5">
                          <span
                            className="h-9 w-9 rounded-lg flex items-center justify-center shrink-0"
                            style={
                              isActive
                                ? isFlagged
                                  ? { backgroundColor: "var(--yellow)", color: "var(--ink)" }
                                  : { backgroundColor: "var(--cobalt)", color: "#ffffff" }
                                : { backgroundColor: "var(--surface-subtle)", color: "var(--ink-muted)" }
                            }
                          >
                            <StepIcon size={19} weight={isActive ? "fill" : "regular"} />
                          </span>
                          <span
                            className="text-[13px] font-heading font-semibold"
                            style={{
                              color: isActive
                                ? isFlagged
                                  ? "var(--ink)"
                                  : "var(--cobalt)"
                                : "var(--ink-subtle)",
                            }}
                          >
                            {tr.introStepLabel} {step.index + 1} / 4
                          </span>
                        </div>
                        <h3 className="font-heading font-bold text-xl leading-snug" style={{ color: "var(--ink)" }}>
                          {step.title}
                        </h3>
                        <p className="text-[15px] leading-relaxed" style={{ color: "var(--ink-muted)" }}>
                          {step.body}
                        </p>
                      </motion.button>

                      {/* Illustration slot directly beside this step — only renders & animates when this step is active */}
                      <div className="col-span-7 min-h-[19rem] flex items-center">
                        <AnimatePresence mode="wait">
                          {isActive && (
                            <motion.div
                              key={`stage-${step.index}-${outcome}`}
                              data-active-illustration={step.index}
                              initial={{
                                opacity: 0,
                                y: scrollDirection * 28,
                                scale: 0.96,
                              }}
                              animate={{ opacity: 1, y: 0, scale: 1 }}
                              exit={{
                                opacity: 0,
                                y: scrollDirection * -22,
                                scale: 0.97,
                              }}
                              transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
                              className="w-full rounded-2xl border p-5 sm:p-6 space-y-4"
                              style={{
                                backgroundColor: "var(--bg)",
                                borderColor: isFlagged ? "var(--yellow-border)" : "var(--border-strong)",
                                boxShadow: "var(--shadow-paper)",
                              }}
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-heading font-semibold text-[15px]" style={{ color: "var(--ink)" }}>
                                  {step.title}
                                </span>
                                <div className="flex items-center gap-1.5" aria-hidden="true">
                                  {[0, 1, 2, 3].map((dot) => (
                                    <span
                                      key={dot}
                                      className="h-2 w-6 rounded-full"
                                      style={{
                                        backgroundColor:
                                          dot <= step.index ? "var(--cobalt)" : "var(--border-strong)",
                                      }}
                                    />
                                  ))}
                                </div>
                              </div>

                              {renderStageVisual(step.index)}
                            </motion.div>
                          )}
                        </AnimatePresence>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {/* Flat Vertical Stack for Mobile (< md) AND prefers-reduced-motion */}
            <div className={prefersReducedMotion ? "space-y-6" : "md:hidden space-y-6"}>
              {storySteps.map((step) => {
                const StepIcon = step.Icon;
                return (
                  <article
                    key={step.index}
                    className="rounded-xl border p-4 sm:p-5 space-y-4"
                    style={{
                      backgroundColor: "var(--bg)",
                      borderColor: "var(--border)",
                    }}
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-center gap-2">
                        <span
                          className="h-7 w-7 rounded-md flex items-center justify-center shrink-0"
                          style={{ backgroundColor: "var(--cobalt-soft)", color: "var(--cobalt)" }}
                        >
                          <StepIcon size={16} weight="bold" />
                        </span>
                        <span className="text-[13px] font-heading font-semibold" style={{ color: "var(--cobalt)" }}>
                          {tr.introStepLabel} {step.index + 1} / 4
                        </span>
                      </div>
                      <h3 className="font-heading font-bold text-[17px]" style={{ color: "var(--ink)" }}>
                        {step.title}
                      </h3>
                      <p className="text-[14px] leading-relaxed" style={{ color: "var(--ink-muted)" }}>
                        {step.body}
                      </p>
                    </div>
                    {renderStageVisual(step.index)}
                  </article>
                );
              })}
            </div>
          </div>
        </section>

        {/* SECTION 3: HONEST SYNTHETIC BENCHMARK RESULTS (test_v3) */}
        <section className="max-w-6xl mx-auto px-4 sm:px-8 py-14 sm:py-20 space-y-6">
          <div className="max-w-3xl space-y-2">
            <p className="font-heading font-semibold text-[14px]" style={{ color: "var(--cobalt)" }}>
              {tr.introResultsEyebrow}
            </p>
            <h2 className="font-heading font-bold text-2xl sm:text-3xl tracking-tight" style={{ color: "var(--ink)" }}>
              {tr.introResultsTitle}
            </h2>
            <p className="text-[15px] sm:text-[16px]" style={{ color: "var(--ink-muted)" }}>
              {tr.introResultsSubtitle}
            </p>
          </div>

          <div className="desk-surface rounded-2xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-start border-collapse min-w-[600px]">
                <thead>
                  <tr
                    className="border-b text-[13px] font-heading font-semibold"
                    style={{
                      backgroundColor: "var(--surface-subtle)",
                      borderColor: "var(--border)",
                      color: "var(--ink-muted)",
                    }}
                  >
                    <th className="py-3 px-4 text-start">{tr.introResultsColSetup}</th>
                    <th className="py-3 px-4 text-start">{tr.introResultsColFalse}</th>
                    <th className="py-3 px-4 text-start">{tr.introResultsColClean}</th>
                    <th className="py-3 px-4 text-start">{tr.introResultsColNote}</th>
                  </tr>
                </thead>
                <tbody className="divide-y text-[14px]" style={{ borderColor: "var(--border)" }}>
                  {benchmarkRows.map((row) => (
                    <tr
                      key={row.key}
                      style={{
                        backgroundColor: row.isZeroFalse ? "var(--bg)" : "var(--surface)",
                      }}
                    >
                      <td className="py-3.5 px-4 font-semibold" style={{ color: "var(--ink)" }}>
                        {row.setup}
                      </td>
                      <td className="py-3.5 px-4 tabular-nums font-bold">
                        <span
                          className="inline-block rounded px-2 py-0.5"
                          style={
                            row.isZeroFalse
                              ? { backgroundColor: "var(--green-soft)", color: "var(--green)" }
                              : { backgroundColor: "var(--red-soft)", color: "var(--red)" }
                          }
                        >
                          {row.falseApprovals}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 tabular-nums font-semibold" style={{ color: "var(--ink)" }}>
                        {row.cleanApproved}
                      </td>
                      <td className="py-3.5 px-4" style={{ color: "var(--ink-muted)" }}>
                        {row.note}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div
              className="px-4 sm:px-5 py-3.5 border-t text-[14px] leading-relaxed"
              style={{
                backgroundColor: "var(--yellow-soft)",
                borderColor: "var(--yellow-border)",
                color: "var(--ink)",
              }}
            >
              {tr.introResultsDisclosure}
            </div>
          </div>
        </section>

        {/* SECTION 4: FEATURE CARDS WITH SUBTLE 3D HOVER */}
        <section
          className="border-t border-b py-14 sm:py-20"
          style={{
            backgroundColor: "var(--surface)",
            borderColor: "var(--border)",
          }}
        >
          <div className="max-w-6xl mx-auto px-4 sm:px-8 space-y-8">
            <div className="max-w-2xl space-y-2">
              <p className="font-heading font-semibold text-[14px]" style={{ color: "var(--cobalt)" }}>
                {tr.introFeaturesEyebrow}
              </p>
              <h2 className="font-heading font-bold text-2xl sm:text-3xl tracking-tight" style={{ color: "var(--ink)" }}>
                {tr.introFeaturesTitle}
              </h2>
              <p className="text-[15px] sm:text-[16px]" style={{ color: "var(--ink-muted)" }}>
                {tr.introFeaturesSubtitle}
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
              {featureCards.map(({ key, title, body, Icon, accent, accentBg }) => (
                <article
                  key={key}
                  className="desk-card-3d desk-surface rounded-xl p-5 sm:p-6 space-y-3"
                >
                  <div
                    className="h-10 w-10 rounded-lg flex items-center justify-center"
                    style={{ backgroundColor: accentBg, color: accent }}
                  >
                    <Icon size={21} weight="duotone" />
                  </div>
                  <h3 className="font-heading font-bold text-[17px]" style={{ color: "var(--ink)" }}>
                    {title}
                  </h3>
                  <p className="text-[14px] leading-relaxed" style={{ color: "var(--ink-muted)" }}>
                    {body}
                  </p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* SECTION 5: REAL SCREENS GALLERY (LAZY-LOADED) */}
        <section className="max-w-6xl mx-auto px-4 sm:px-8 py-14 sm:py-20 space-y-6">
          <div className="max-w-2xl space-y-2">
            <p className="font-heading font-semibold text-[14px]" style={{ color: "var(--cobalt)" }}>
              {tr.introGalleryEyebrow}
            </p>
            <h2 className="font-heading font-bold text-2xl sm:text-3xl tracking-tight" style={{ color: "var(--ink)" }}>
              {tr.introGalleryTitle}
            </h2>
            <p className="text-[15px] sm:text-[16px]" style={{ color: "var(--ink-muted)" }}>
              {tr.introGallerySubtitle}
            </p>
          </div>

          <div className="flex flex-wrap gap-2" role="tablist" aria-label={tr.introGalleryTitle}>
            {screens.map((screen) => {
              const selected = screen.key === currentScreen.key;
              return (
                <button
                  key={screen.key}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => setActiveScreen(screen.key)}
                  className="rounded-lg border px-3.5 py-2 text-[14px] font-semibold cursor-pointer"
                  style={
                    selected
                      ? {
                          backgroundColor: "var(--cobalt)",
                          borderColor: "var(--cobalt)",
                          color: "#ffffff",
                        }
                      : {
                          backgroundColor: "var(--surface)",
                          borderColor: "var(--border-strong)",
                          color: "var(--ink)",
                        }
                  }
                >
                  {screen.label}
                </button>
              );
            })}
          </div>

          <figure className="ruled-sheet rounded-2xl overflow-hidden">
            <div className="p-2 sm:p-3 border-b" style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}>
              <img
                src={currentScreen.src}
                alt={currentScreen.label}
                loading="lazy"
                decoding="async"
                className="w-full h-auto rounded-lg border block"
                style={{ borderColor: "var(--border)" }}
              />
            </div>
            <figcaption className="px-5 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <span className="font-heading font-semibold text-[15px]" style={{ color: "var(--ink)" }}>
                {currentScreen.label}
              </span>
              <span className="text-[14px]" style={{ color: "var(--ink-muted)" }}>
                {currentScreen.desc}
              </span>
            </figcaption>
          </figure>
        </section>

        {/* SECTION 6: CLOSING CTA */}
        <section className="max-w-6xl mx-auto px-4 sm:px-8 pb-16">
          <div className="ruled-sheet rounded-2xl p-6 sm:p-10 flex flex-col md:flex-row md:items-center justify-between gap-6">
            <div className="max-w-2xl space-y-2">
              <h2 className="font-heading font-bold text-2xl sm:text-3xl tracking-tight" style={{ color: "var(--ink)" }}>
                {tr.introCtaTitle}
              </h2>
              <p className="text-[15px] sm:text-[16px]" style={{ color: "var(--ink-muted)" }}>
                {tr.introCtaBody}
              </p>
            </div>
            <button
              type="button"
              onClick={onOpenDesk}
              className="inline-flex items-center justify-center gap-2 rounded-lg px-6 py-3.5 text-[15px] font-semibold text-white shrink-0 cursor-pointer"
              style={{ backgroundColor: "var(--cobalt)" }}
            >
              <span>{tr.introOpenDesk}</span>
              <ForwardArrow size={18} weight="bold" />
            </button>
          </div>
        </section>
      </main>

      <footer
        className="border-t py-6 px-4 sm:px-8 text-center text-[13px]"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border)",
          color: "var(--ink-subtle)",
        }}
      >
        <div className="max-w-6xl mx-auto">{tr.introFooterNote}</div>
      </footer>
    </div>
  );
}
