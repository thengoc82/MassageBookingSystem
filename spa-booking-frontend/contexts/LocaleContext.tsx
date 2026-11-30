"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import english from "@/messages/en.json";
import vietnamese from "@/messages/vi.json";

export type Locale = "vi" | "en";
const STORAGE_KEY = "massage-booking-language";
type Dictionary = Record<string, string>;
type Values = Record<string, string | number>;
const interpolate = (template: string, values?: Values) =>
  template.replace(/\{(\w+)\}/g, (_, name: string) => String(values?.[name] ?? `{${name}}`));
type LocaleValue = {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  t: (key: string, values?: Values) => string;
};

const LocaleContext = createContext<LocaleValue>({
  locale: "en",
  setLocale: () => {},
  t: interpolate,
});

export function LocaleProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>("vi");

  useEffect(() => {
    let active = true;
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "vi" || saved === "en") {
        queueMicrotask(() => { if (active) setLocaleState(saved); });
      }
    } catch { /* Storage may be disabled; Vietnamese stays the default. */ }
    return () => { active = false; };
  }, []);

  useEffect(() => {
    document.documentElement.lang = locale;
    document.title = locale === "vi" ? "Đặt lịch massage AI" : "AI Massage Booking";
  }, [locale]);

  const setLocale = useCallback((value: Locale) => {
    setLocaleState(value);
    try { localStorage.setItem(STORAGE_KEY, value); } catch { /* Keep this session's choice. */ }
  }, []);

  const t = useCallback((key: string, values?: Values) => {
    const dictionary: Dictionary = locale === "vi" ? vietnamese : english;
    const template = dictionary[key] ?? key;
    return interpolate(template, values);
  }, [locale]);

  const value = useMemo(() => ({ locale, setLocale, t }), [locale, setLocale, t]);
  return <LocaleContext.Provider value={value}>{children}</LocaleContext.Provider>;
}

export function useLocale() {
  return useContext(LocaleContext);
}
