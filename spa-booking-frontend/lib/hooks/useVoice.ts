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

const SILENCE_MS = 1800;

/** Dictation: fills the message box with what the user says. */
export function useSpeechInput(locale: string, onText: (text: string) => void, onFinal?: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const recognition = useRef<Recognition | null>(null);
  const callback = useRef(onText);
  const finalCallback = useRef(onFinal);
  const lastText = useRef("");
  const silence = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => { callback.current = onText; finalCallback.current = onFinal; }, [onText, onFinal]);
  const supported = useClientValue(() => recognitionCtor() !== null);

  const stop = useCallback(() => recognition.current?.stop(), []);

  const start = useCallback(() => {
    const Ctor = recognitionCtor();
    if (!Ctor) return;
    recognition.current?.stop();
    const next = new Ctor();
    next.lang = speechLang(locale);
    next.interimResults = true;
    // Keep listening through short pauses ("mười ... ba giờ"); stop after a quiet moment.
    next.continuous = true;
    next.onresult = (event) => {
      const text = Array.from(event.results).map((result) => result[0].transcript).join(" ").trim();
      if (text) {
        lastText.current = text;
        callback.current(text);
        if (silence.current) clearTimeout(silence.current);
        silence.current = setTimeout(() => next.stop(), SILENCE_MS);
      }
    };
    next.onend = () => {
      if (silence.current) clearTimeout(silence.current);
      setListening(false);
      const text = lastText.current;
      lastText.current = "";
      if (text) finalCallback.current?.(text);
    };
    next.onerror = () => setListening(false);
    recognition.current = next;
    lastText.current = "";
    setListening(true);
    try { next.start(); } catch { setListening(false); }
  }, [locale]);

  useEffect(() => () => recognition.current?.stop(), []);

  return { supported, listening, start, stop };
}

const MAX_RECORDING_MS = 60_000;
const NO_SPEECH_MS = 8_000;   // nobody spoke: stop instead of recording silence
const END_SILENCE_MS = 1_500; // quiet after speech: the sentence is finished
const SPEECH_LEVEL = 0.03;    // RMS of the mic signal that counts as speech
const RECORDING_TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];

function recordingSupported(): boolean {
  return typeof window !== "undefined" && typeof MediaRecorder !== "undefined"
    && !!navigator.mediaDevices?.getUserMedia;
}

export type VoiceMessageStatus = "idle" | "recording" | "transcribing";

/**
 * Voice message: records the microphone, uploads the audio to the chatbot's
 * /transcribe endpoint, and hands the recognised text to onTranscript (which sends it).
 * Nothing is kept on the device after the upload.
 */
export function useVoiceMessage(
  baseUrl: string, sessionId: string, locale: string,
  onTranscript: (text: string) => void,
  onError: (reason: "unavailable" | "failed" | "denied" | "empty") => void,
) {
  const [status, setStatus] = useState<VoiceMessageStatus>("idle");
  const [level, setLevel] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const supported = useClientValue(recordingSupported);
  const meter = useRef<{ timer: ReturnType<typeof setInterval>; context: AudioContext } | null>(null);
  const heardSpeech = useRef(false);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cancelled = useRef(false);
  const callbacks = useRef({ onTranscript, onError });
  useEffect(() => { callbacks.current = { onTranscript, onError }; }, [onTranscript, onError]);

  const release = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    if (meter.current) {
      clearInterval(meter.current.timer);
      void meter.current.context.close().catch(() => {});
      meter.current = null;
    }
    setLevel(0);
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
  }, []);

  const upload = useCallback(async (blob: Blob) => {
    setStatus("transcribing");
    try {
      const response = await fetch(`${baseUrl}/transcribe`, {
        method: "POST",
        headers: { "Content-Type": blob.type.split(";")[0] || "audio/webm", "X-Session-Id": sessionId, "X-Locale": locale },
        body: blob,
      });
      if (response.status === 503) { callbacks.current.onError("unavailable"); return; }
      if (!response.ok) { callbacks.current.onError("failed"); return; }
      const { text } = (await response.json()) as { text?: string };
      if (text?.trim()) callbacks.current.onTranscript(text.trim());
      else callbacks.current.onError("empty");
    } catch {
      callbacks.current.onError("failed");
    } finally {
      setStatus("idle");
    }
  }, [baseUrl, sessionId, locale]);

  const start = useCallback(async () => {
    if (!recordingSupported() || recorder.current) return;
    cancelled.current = false;
    let media: MediaStream;
    try {
      media = await navigator.mediaDevices.getUserMedia({
        // Clean, mono speech is what makes recognition accurate.
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch {
      callbacks.current.onError("denied");
      return;
    }
    stream.current = media;
    const mimeType = RECORDING_TYPES.find((type) => MediaRecorder.isTypeSupported(type));
    const next = new MediaRecorder(media, { ...(mimeType ? { mimeType } : {}), audioBitsPerSecond: 64_000 });
    const chunks: Blob[] = [];
    next.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
    next.onstop = () => {
      recorder.current = null;
      release();
      if (cancelled.current) { setStatus("idle"); return; }
      if (!chunks.length || !heardSpeech.current) { setStatus("idle"); callbacks.current.onError("empty"); return; }
      void upload(new Blob(chunks, { type: next.mimeType || mimeType || "audio/webm" }));
    };
    recorder.current = next;
    heardSpeech.current = false;
    // Without Web Audio we cannot tell speech from silence, so keep the recording.
    const Audio = window.AudioContext
      || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (Audio) {
      try {
        const context = new Audio();
        const analyser = context.createAnalyser();
        analyser.fftSize = 512;
        context.createMediaStreamSource(media).connect(analyser);
        const samples = new Uint8Array(analyser.fftSize);
        const startedAt = Date.now();
        let lastLoud = startedAt;
        const timer = setInterval(() => {
          analyser.getByteTimeDomainData(samples);
          let sum = 0;
          for (const value of samples) sum += ((value - 128) / 128) ** 2;
          const rms = Math.sqrt(sum / samples.length);
          const now = Date.now();
          setLevel(Math.min(1, rms * 5));
          setElapsed(Math.floor((now - startedAt) / 1000));
          if (rms > SPEECH_LEVEL) { heardSpeech.current = true; lastLoud = now; }
          const done = heardSpeech.current ? now - lastLoud > END_SILENCE_MS : now - startedAt > NO_SPEECH_MS;
          if (done && next.state === "recording") next.stop();
        }, 100);
        meter.current = { timer, context };
      } catch {
        heardSpeech.current = true;
      }
    } else {
      heardSpeech.current = true;
    }
    setElapsed(0);
    next.start();
    setStatus("recording");
    timer.current = setTimeout(() => { if (next.state === "recording") next.stop(); }, MAX_RECORDING_MS);
  }, [release, upload]);

  const stop = useCallback(() => {
    if (recorder.current?.state === "recording") recorder.current.stop();
  }, []);

  const cancel = useCallback(() => {
    cancelled.current = true;
    if (recorder.current?.state === "recording") recorder.current.stop();
  }, []);

  useEffect(() => () => {
    cancelled.current = true;
    if (recorder.current?.state === "recording") recorder.current.stop();
    release();
  }, [release]);

  return { supported, status, level, elapsed, start, stop, cancel };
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
