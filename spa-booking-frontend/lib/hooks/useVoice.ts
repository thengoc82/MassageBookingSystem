"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

/** Minimal shape of the browser Web Speech API objects we use (not in lib.dom for every TS version). */
type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
  start: () => void;
  stop: () => void;
};
type RecognitionCtor = new () => Recognition;

export const SPEAK_KEY = "chatSpeakReplies";

export const speechLang = (locale: string) => (locale === "vi" ? "vi-VN" : "en-US");

function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

const noopSubscribe = () => () => {};
/** True only in the browser after hydration, so server and first client render agree. */
function useClientValue(read: () => boolean): boolean {
  return useSyncExternalStore(noopSubscribe, read, () => false);
}

/** Turn a chat reply (markdown) into something that sounds natural when read aloud. */
export function plainSpeech(markdown: string): string {
  return markdown
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[|*_`#>~]/g, " ")
    .replace(/^\s*-{3,}\s*$/gm, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** Dictation: fills the message box with what the user says. */
export function useSpeechInput(locale: string, onText: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const recognition = useRef<Recognition | null>(null);
  const callback = useRef(onText);
  useEffect(() => { callback.current = onText; }, [onText]);
  const supported = useClientValue(() => recognitionCtor() !== null);

  const stop = useCallback(() => recognition.current?.stop(), []);

  const start = useCallback(() => {
    const Ctor = recognitionCtor();
    if (!Ctor) return;
    recognition.current?.stop();
    const next = new Ctor();
    next.lang = speechLang(locale);
    next.interimResults = true;
    next.continuous = false;
    next.onresult = (event) => {
      const text = Array.from(event.results).map((result) => result[0].transcript).join(" ").trim();
      if (text) callback.current(text);
    };
    next.onend = () => setListening(false);
    next.onerror = () => setListening(false);
    recognition.current = next;
    setListening(true);
    try { next.start(); } catch { setListening(false); }
  }, [locale]);

  useEffect(() => () => recognition.current?.stop(), []);

  return { supported, listening, start, stop };
}

/** Reads assistant replies aloud when the user turns it on; the choice is remembered. */
export function useSpeechOutput(locale: string) {
  const supported = useClientValue(() => "speechSynthesis" in window);
  const [choice, setChoice] = useState<boolean | null>(null);
  const stored = useClientValue(() => window.localStorage.getItem(SPEAK_KEY) === "1");
  const enabled = choice ?? stored;

  const cancel = useCallback(() => { if (supported) window.speechSynthesis.cancel(); }, [supported]);

  const speak = useCallback((text: string) => {
    if (!supported) return;
    const spoken = plainSpeech(text);
    if (!spoken) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(spoken);
    utterance.lang = speechLang(locale);
    window.speechSynthesis.speak(utterance);
  }, [supported, locale]);

  const toggle = useCallback(() => {
    const next = !(choice ?? window.localStorage.getItem(SPEAK_KEY) === "1");
    window.localStorage.setItem(SPEAK_KEY, next ? "1" : "0");
    if (!next && "speechSynthesis" in window) window.speechSynthesis.cancel();
    setChoice(next);
  }, [choice]);

  useEffect(() => cancel, [cancel]);

  return { supported, enabled, toggle, speak, cancel };
}
