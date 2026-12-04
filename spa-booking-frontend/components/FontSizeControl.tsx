"use client";

import { useSyncExternalStore } from "react";
import { useLocale } from "@/contexts/LocaleContext";

/** Root font-size multipliers. Tailwind sizes are rem-based, so this scales the whole interface. */
export const FONT_SCALES = [1, 1.125, 1.25, 1.375] as const;
export const DEFAULT_FONT_SCALE_INDEX = 1;
export const FONT_SCALE_KEY = "fontScaleIndex";

const listeners = new Set<() => void>();

function readIndex(): number {
  try {
    const raw = window.localStorage.getItem(FONT_SCALE_KEY);
    const stored = raw === null ? NaN : Number(raw);
    if (Number.isInteger(stored) && stored >= 0 && stored < FONT_SCALES.length) return stored;
  } catch {
    // Storage can be blocked; fall back to the default size.
  }
  return DEFAULT_FONT_SCALE_INDEX;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const onStorage = (event: StorageEvent) => { if (event.key === FONT_SCALE_KEY) listener(); };
  window.addEventListener("storage", onStorage);
  return () => { listeners.delete(listener); window.removeEventListener("storage", onStorage); };
}

export default function FontSizeControl() {
  const { t } = useLocale();
  const index = useSyncExternalStore(subscribe, readIndex, () => DEFAULT_FONT_SCALE_INDEX);

  function change(next: number) {
    document.documentElement.style.setProperty("--font-scale", String(FONT_SCALES[next]));
    try { window.localStorage.setItem(FONT_SCALE_KEY, String(next)); } catch { /* ignore */ }
    listeners.forEach(listener => listener());
  }

  const button = "flex h-8 min-w-8 items-center justify-center rounded-md border border-white/30 px-2 font-semibold text-white hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white";
  return (
    <div role="group" aria-label={t("Text size")} className="flex items-center gap-1.5">
      <button type="button" className={`${button} text-xs`} aria-label={t("Decrease text size")}
        disabled={index === 0} onClick={() => change(index - 1)}>A−</button>
      <button type="button" className={`${button} text-base`} aria-label={t("Increase text size")}
        disabled={index === FONT_SCALES.length - 1} onClick={() => change(index + 1)}>A+</button>
    </div>
  );
}
