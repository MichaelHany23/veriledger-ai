import {
  ArrowLeftIcon,
  ArrowRightIcon,
  CheckCircleIcon,
  CircleNotchIcon,
  GlobeIcon,
  ShieldCheckIcon,
  UserIcon,
  XCircleIcon,
} from "@phosphor-icons/react";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "../api";
import { t } from "../i18n";
import type { Lang, User } from "../types";

interface Props {
  lang: Lang;
  onToggleLang: () => void;
  onLoginSuccess: (token: string, user: User) => void;
  onBackToIntro?: () => void;
}

export function LoginView({ lang, onToggleLang, onLoginSuccess, onBackToIntro }: Props) {
  const tr = t(lang);
  const BackArrow = lang === "ar" ? ArrowRightIcon : ArrowLeftIcon;
  const [email, setEmail] = useState("admin@veriledger.local");
  const [password, setPassword] = useState("Admin123!");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const highlights =
    lang === "ar"
      ? [
          "يقرأ الفواتير الرقمية والممسوحة ضوئياً بالعربية والإنجليزية.",
          "يتحقق من الضريبة ورقم الآيبان وأوامر الشراء وسندات الاستلام.",
          "يرحّل القيود المتزنة تلقائياً ويحوّل أي فرق لمراجعة شخص.",
        ]
      : [
          "Reads digital and scanned invoices in English and Arabic.",
          "Checks VAT rates, supplier bank details, orders, and goods received.",
          "Posts balanced entries automatically and sets exceptions aside for review.",
        ];

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.login(email, password);
      onLoginSuccess(res.access_token, res.user);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : tr.loginFailed);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div
      dir={lang === "ar" ? "rtl" : "ltr"}
      className="min-h-screen flex flex-col"
      style={{ backgroundColor: "var(--bg)", color: "var(--ink)" }}
    >
      {/* Top Bar */}
      <header className="max-w-5xl w-full mx-auto px-5 sm:px-8 pt-6 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div
            className="h-9 w-9 rounded-lg flex items-center justify-center font-heading font-bold text-base text-white shrink-0"
            style={{ backgroundColor: "var(--cobalt)" }}
            aria-hidden="true"
          >
            قَ
          </div>
          <div className="leading-tight">
            <div className="font-heading font-bold text-[16px]" style={{ color: "var(--ink)" }}>
              {tr.brand}
            </div>
            <div className="text-[13px]" style={{ color: "var(--ink-subtle)" }}>
              {tr.brandAr}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 sm:gap-3">
          {onBackToIntro && (
            <button
              type="button"
              onClick={onBackToIntro}
              className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-[14px] font-medium cursor-pointer"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border-strong)",
                color: "var(--ink)",
              }}
            >
              <BackArrow size={16} color="var(--cobalt)" />
              <span>{tr.backToIntro}</span>
            </button>
          )}
          <button
            type="button"
            onClick={onToggleLang}
            className="inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 text-[14px] font-medium cursor-pointer"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border-strong)",
              color: "var(--ink)",
            }}
          >
            <GlobeIcon size={17} color="var(--cobalt)" />
            <span>{tr.switchLang}</span>
          </button>
        </div>
      </header>

      {/* Main Split Stage */}
      <main className="flex-1 max-w-5xl w-full mx-auto px-5 sm:px-8 py-10 sm:py-14 grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
        {/* Left Editorial Column */}
        <section className="lg:col-span-6 space-y-6">
          <div className="space-y-3">
            <div
              className="inline-flex items-center gap-2 rounded-md px-3 py-1 text-[14px] font-semibold"
              style={{ backgroundColor: "var(--yellow)", color: "var(--ink)" }}
            >
              <ShieldCheckIcon size={17} weight="bold" />
              <span>{tr.loginHeroEyebrow}</span>
            </div>

            <h1
              className="font-heading font-bold text-3xl sm:text-4xl tracking-tight leading-tight"
              style={{ color: "var(--ink)" }}
            >
              {tr.loginHeroTitle}
            </h1>

            <p className="text-[16px] leading-relaxed" style={{ color: "var(--ink-muted)" }}>
              {tr.tagline}
            </p>
          </div>

          <ul className="space-y-3 pt-1">
            {highlights.map((line) => (
              <li key={line} className="flex items-start gap-2.5 text-[15px]" style={{ color: "var(--ink)" }}>
                <CheckCircleIcon
                  size={20}
                  weight="fill"
                  color="var(--green)"
                  className="mt-0.5 shrink-0"
                />
                <span>{line}</span>
              </li>
            ))}
          </ul>
        </section>

        {/* Right Paper Sign-In Sheet */}
        <section className="lg:col-span-6 flex justify-center lg:justify-end">
          <div className="ruled-sheet w-full max-w-md rounded-2xl p-6 sm:p-8 space-y-6">
            <div>
              <h2 className="font-heading font-bold text-xl" style={{ color: "var(--ink)" }}>
                {tr.loginTitle}
              </h2>
              <p className="text-[15px] mt-1" style={{ color: "var(--ink-muted)" }}>
                {tr.loginSubtitle}
              </p>
            </div>

            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="login-email"
                  className="block font-heading text-[14px] font-semibold"
                  style={{ color: "var(--ink)" }}
                >
                  {tr.email}
                </label>
                <input
                  id="login-email"
                  type="email"
                  required
                  dir="ltr"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full rounded-lg border px-3.5 py-2.5 text-[15px]"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border-strong)",
                    color: "var(--ink)",
                  }}
                />
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="login-password"
                  className="block font-heading text-[14px] font-semibold"
                  style={{ color: "var(--ink)" }}
                >
                  {tr.password}
                </label>
                <input
                  id="login-password"
                  type="password"
                  required
                  dir="ltr"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-lg border px-3.5 py-2.5 text-[15px]"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border-strong)",
                    color: "var(--ink)",
                  }}
                />
              </div>

              {error && (
                <div
                  role="alert"
                  className="rounded-lg border px-3.5 py-2.5 text-[14px] flex items-center gap-2"
                  style={{
                    backgroundColor: "var(--red-soft)",
                    borderColor: "var(--red-border)",
                    color: "var(--ink)",
                  }}
                >
                  <XCircleIcon size={18} weight="fill" color="var(--red)" className="shrink-0" />
                  <span>{error}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={loading}
                className="w-full inline-flex items-center justify-center gap-2 rounded-lg px-4 py-3 text-[15px] font-semibold text-white cursor-pointer disabled:opacity-50"
                style={{ backgroundColor: "var(--cobalt)" }}
              >
                {loading && <CircleNotchIcon size={18} className="animate-spin" />}
                <span>{loading ? tr.signingIn : tr.signIn}</span>
              </button>
            </form>

            <div className="pt-4 border-t space-y-2.5" style={{ borderColor: "var(--border)" }}>
              <p className="text-[14px]" style={{ color: "var(--ink-muted)" }}>
                {tr.demoAccounts}
              </p>
              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => {
                    setEmail("admin@veriledger.local");
                    setPassword("Admin123!");
                  }}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-[14px] font-semibold cursor-pointer"
                  style={{
                    backgroundColor: "var(--surface-subtle)",
                    borderColor: "var(--border-strong)",
                    color: "var(--ink)",
                  }}
                >
                  <ShieldCheckIcon size={16} color="var(--cobalt)" />
                  <span>{tr.fillAdmin}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEmail("reviewer@veriledger.local");
                    setPassword("Reviewer123!");
                  }}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-[14px] font-semibold cursor-pointer"
                  style={{
                    backgroundColor: "var(--surface-subtle)",
                    borderColor: "var(--border-strong)",
                    color: "var(--ink)",
                  }}
                >
                  <UserIcon size={16} color="var(--green)" />
                  <span>{tr.fillReviewer}</span>
                </button>
              </div>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
