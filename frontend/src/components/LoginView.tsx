import { useState, type FormEvent } from "react";
import { api, ApiError } from "../api";
import { t } from "../i18n";
import type { Lang, User } from "../types";
import { TiltCard3D } from "./TiltCard3D";
import { VaultCube3D } from "./VaultCube3D";

interface Props {
  lang: Lang;
  onToggleLang: () => void;
  onLoginSuccess: (token: string, user: User) => void;
}

export function LoginView({ lang, onToggleLang, onLoginSuccess }: Props) {
  const tr = t(lang);
  const [email, setEmail] = useState("admin@veriledger.local");
  const [password, setPassword] = useState("Admin123!");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const features = [
    { icon: "◈", title: tr.featureDualReader, sub: tr.featureDualReaderSub, tone: "emerald" },
    { icon: "⛨", title: tr.featureRules, sub: tr.featureRulesSub, tone: "sky" },
    { icon: "◇", title: tr.featureVat, sub: tr.featureVatSub, tone: "amber" },
    { icon: "▦", title: tr.featureLedger, sub: tr.featureLedgerSub, tone: "emerald" },
  ] as const;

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
    <div dir={lang === "ar" ? "rtl" : "ltr"} className="spatial-canvas flex flex-col">
      <div className="perspective-grid" aria-hidden="true" />
      <div className="orb orb-emerald" aria-hidden="true" />
      <div className="orb orb-cyan" aria-hidden="true" />
      <div className="orb orb-amber" aria-hidden="true" />

      {/* Top micro bar */}
      <div className="relative z-10 max-w-6xl w-full mx-auto px-6 pt-6 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-emerald-500/25 to-sky-500/15 border border-emerald-400/40 shadow-[0_0_18px_rgba(16,185,129,0.28)] flex items-center justify-center text-emerald-200 font-extrabold text-sm">
            قَ
          </div>
          <span className="font-bold tracking-tight text-sm text-slate-100">{tr.brand}</span>
        </div>

        <button
          type="button"
          onClick={onToggleLang}
          className="btn-3d btn-3d-slate rounded-xl px-3.5 py-2 text-xs"
        >
          {tr.switchLang}
        </button>
      </div>

      {/* Main 3D Split Stage */}
      <main className="relative z-10 flex-1 max-w-6xl w-full mx-auto px-6 py-10 grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
        {/* Hero Column */}
        <section className="lg:col-span-7 space-y-7 text-center lg:text-start">
          <div className="flex flex-col lg:flex-row items-center gap-6">
            <div className="shrink-0">
              <VaultCube3D size="lg" />
            </div>
            <div className="space-y-3">
              <div className="inline-flex items-center gap-2 rounded-full border border-emerald-400/35 bg-emerald-500/10 px-3.5 py-1 text-[11px] font-semibold tracking-wider text-emerald-200 shadow-[0_0_20px_rgba(16,185,129,0.18)]">
                <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
                {tr.loginHeroEyebrow}
              </div>
              <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight text-white leading-tight">
                {tr.loginHeroTitle}
              </h1>
              <p className="text-sm text-slate-300/90 leading-relaxed max-w-xl">
                {tr.tagline}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            {features.map((f) => (
              <TiltCard3D
                key={f.title}
                maxTilt={5}
                className="card-3d card-3d-hover rounded-2xl p-4 text-start"
              >
                <div className="flex items-start gap-3">
                  <div
                    className={`h-9 w-9 shrink-0 rounded-xl border flex items-center justify-center text-base font-bold ${
                      f.tone === "emerald"
                        ? "border-emerald-400/35 bg-emerald-500/15 text-emerald-300"
                        : f.tone === "sky"
                          ? "border-sky-400/35 bg-sky-500/15 text-sky-300"
                          : "border-amber-400/35 bg-amber-500/15 text-amber-300"
                    }`}
                  >
                    {f.icon}
                  </div>
                  <div className="min-w-0">
                    <div className="text-xs font-bold text-slate-100">{f.title}</div>
                    <div className="text-[11px] text-slate-400 mt-0.5 leading-snug">{f.sub}</div>
                  </div>
                </div>
              </TiltCard3D>
            ))}
          </div>
        </section>

        {/* Sign-In Vault Card */}
        <section className="lg:col-span-5 flex justify-center lg:justify-end">
          <TiltCard3D maxTilt={4} className="card-3d w-full max-w-md rounded-3xl p-7 sm:p-8">
            <div className="space-y-6">
              <div>
                <h2 className="text-xl font-bold tracking-tight text-white">{tr.loginTitle}</h2>
                <p className="text-xs text-slate-400 mt-1">{tr.loginSubtitle}</p>
              </div>

              <form onSubmit={handleSubmit} className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                    {tr.email}
                  </label>
                  <input
                    type="email"
                    required
                    dir="ltr"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="card-3d-inset w-full rounded-xl px-3.5 py-2.5 text-sm text-slate-100 focus:border-emerald-400 focus:ring-1 focus:ring-emerald-400/40 focus:outline-none transition"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                    {tr.password}
                  </label>
                  <input
                    type="password"
                    required
                    dir="ltr"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="card-3d-inset w-full rounded-xl px-3.5 py-2.5 text-sm text-slate-100 focus:border-emerald-400 focus:ring-1 focus:ring-emerald-400/40 focus:outline-none transition"
                  />
                </div>

                {error && (
                  <div className="rounded-xl border border-rose-400/40 bg-rose-500/15 px-3.5 py-2.5 text-xs text-rose-200">
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={loading}
                  className="btn-3d btn-3d-emerald w-full rounded-xl px-4 py-3 text-sm"
                >
                  {loading ? tr.signingIn : tr.signIn}
                </button>
              </form>

              <div className="pt-4 border-t border-white/10 space-y-2.5">
                <p className="text-[11px] text-slate-400">{tr.demoAccounts}</p>
                <div className="grid grid-cols-2 gap-2.5">
                  <button
                    type="button"
                    onClick={() => {
                      setEmail("admin@veriledger.local");
                      setPassword("Admin123!");
                    }}
                    className="btn-3d btn-3d-slate rounded-xl px-3 py-2 text-xs text-amber-200 border-amber-400/30"
                  >
                    {tr.fillAdmin}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setEmail("reviewer@veriledger.local");
                      setPassword("Reviewer123!");
                    }}
                    className="btn-3d btn-3d-slate rounded-xl px-3 py-2 text-xs text-sky-200 border-sky-400/30"
                  >
                    {tr.fillReviewer}
                  </button>
                </div>
              </div>
            </div>
          </TiltCard3D>
        </section>
      </main>
    </div>
  );
}
