import { useState } from "react";

type Lang = "en" | "ar";

export default function App() {
  const [lang, setLang] = useState<Lang>("en");
  const isArabic = lang === "ar";

  return (
    <div
      dir={isArabic ? "rtl" : "ltr"}
      className="min-h-screen bg-slate-950 text-slate-100 flex flex-col items-center justify-center p-6"
    >
      <div className="max-w-xl w-full rounded-2xl border border-slate-800 bg-slate-900/70 p-8 shadow-xl space-y-6">
        <div className="flex items-center justify-between gap-4">
          <h1 className="text-2xl font-semibold tracking-tight">
            {isArabic ? "قَيد — التحقق الحتمي من الفواتير" : "VeriLedger (قَيد)"}
          </h1>
          <button
            type="button"
            onClick={() => setLang(isArabic ? "en" : "ar")}
            className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-sm font-medium hover:bg-slate-700 transition"
          >
            {isArabic ? "English" : "العربية"}
          </button>
        </div>
        <p className="text-slate-300 text-sm leading-relaxed">
          {isArabic
            ? "يقرأ الذكاء الاصطناعي الفاتورة، بينما يقرر الكود الحتمي ما إذا كان يجوز دفعها."
            : "AI reads the invoice, deterministic code decides whether it may be paid."}
        </p>
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-300">
          {isArabic
            ? "الواجهة جاهزة — بانتظار ربط وحدة الرفع وقائمة المراجعة والدفتر."
            : "Console scaffold ready — Upload, Review Queue, Ledger, and Audit views coming next."}
        </div>
      </div>
    </div>
  );
}
