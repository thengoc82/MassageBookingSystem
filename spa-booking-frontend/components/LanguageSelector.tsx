"use client";

import { useLocale } from "@/contexts/LocaleContext";

export default function LanguageSelector() {
  const { locale, setLocale, t } = useLocale();
  return (
    <select
      aria-label={t("Language")}
      value={locale}
      onChange={event => setLocale(event.target.value as "vi" | "en")}
      className="max-w-[9rem] rounded-md border border-white/30 bg-espresso px-2 py-1.5 text-xs text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white sm:text-sm"
    >
      <option value="vi">Tiếng Việt</option>
      <option value="en">English</option>
    </select>
  );
}
