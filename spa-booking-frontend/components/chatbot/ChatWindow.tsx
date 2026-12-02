"use client";
import { useLocale } from "@/contexts/LocaleContext";

import { useEffect, useRef } from "react";
import { X, Loader2 } from "lucide-react";
import { useChat } from "@/lib/hooks/useChat";
import { useAuth } from "@/contexts/AuthContext";
import ChatMessage from "./ChatMessage";
import ConfirmationButtons from "./ConfirmationButtons";

type Props = {
  onClose: () => void;
};

/**
 * ChatWindow
 *
 * Renders the header, scrollable message list, optional confirmation
 * buttons from the last assistant message, the input area, and a
 * disabled state while waiting for a backend response.
 */
export default function ChatWindow({ onClose }: Props) {
  const { t, locale } = useLocale();
  const { user } = useAuth();
  const {
    messages,
    input,
    setInput,
    sendMessage,
    isLoading,
    error,
    pendingConfirmation,
    bookingProgress,
    suggestions = [],
    chooseSuggestion,
    confirm,
    cancel,
  } = useChat(user?.id ?? null);

  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Auto-scroll to bottom whenever messages change
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, isLoading]);

  // Keep focus on input when window opens / after response
  useEffect(() => {
    if (!isLoading && inputRef.current) inputRef.current.focus();
  }, [isLoading]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || isLoading) return;
    sendMessage(input);
    setInput("");
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e as unknown as React.FormEvent);
    }
  };

  return (
    <div
      role="dialog"
      aria-label={t("Chat with booking assistant")}
      className="flex h-[min(720px,calc(100vh-2rem))] w-[420px] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-2xl bg-ivory shadow-2xl ring-1 ring-line"
      style={{ backgroundColor: "var(--card-bg, #FFFCF7)" }}
    >
      {/* Header */}
      <div className="flex items-center gap-3 bg-espresso py-3.5 pl-5 pr-2 text-white" style={{ backgroundColor: "var(--color-espresso, #2B1E16)" }}>
        <span
          aria-hidden="true"
          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-bronze"
        >
          <svg width="24" height="24" viewBox="0 0 28 28">
            <ellipse cx="14" cy="19" rx="11" ry="6" fill="#2B1E16" opacity="0.45" />
            <ellipse cx="14" cy="13" rx="8" ry="4.5" fill="#F4E6D4" />
            <ellipse cx="14" cy="8" rx="5" ry="3" fill="#fff" />
          </svg>
        </span>
        <div className="flex-1 leading-tight">
          <h2 className="font-display text-lg font-bold">{t("Booking Assistant")}</h2>
          <p className="text-[13px] text-bronze-soft">{t("Usually answers within a few seconds")}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label={t("Close chat")}
          className="flex h-11 w-11 items-center justify-center rounded-[10px] transition-colors hover:bg-espresso-2"
        >
          <X size={20} aria-hidden="true" />
        </button>
      </div>

      {/* Messages */}
      <div
        ref={scrollRef}
        className="flex-1 space-y-3 overflow-y-auto bg-cream px-4 py-5"
        style={{ backgroundColor: "var(--color-cream, #F8F2E9)" }}
      >
        {messages.length === 0 && (
          <div className="flex items-start">
            <div className="max-w-[88%] rounded-2xl rounded-bl-sm bg-white px-3.5 py-2.5 text-[15px] leading-relaxed text-espresso ring-1 ring-line">
              {t("Hi, I can help you book a massage, look up a booking, or answer a question. What would you like to do?")}</div>
          </div>
        )}

        {messages.map((m) => (
          <ChatMessage key={m.id} message={m} />
        ))}

        {bookingProgress?.active && (
          <div aria-label={t("Booking progress")} className="rounded-xl bg-white p-3 text-sm text-espresso ring-1 ring-line">
            <p className="font-semibold">{t("Booking progress")}</p>
            <p className="mt-1 text-ink-soft">
              {bookingProgress.stage === "complete" ? t("Booked") :
                t("Next: {stage}", { stage: t(bookingProgress.stage === "confirmation" ? "confirm details" : bookingProgress.stage || "") })}
            </p>
            <dl className="mt-3 divide-y divide-line rounded-lg bg-cream px-3">
              {Object.entries(bookingProgress.details).map(([key, value]) => {
                const label = key === "total_price" ? t("Total price") :
                  key === "booking_code" ? t("booking code") :
                  key === "phone" ? t("Phone Number") :
                  t(key.replaceAll("_", " "));
                const display = key === "phone" ? `••••${String(value).slice(-4)}` :
                  key === "duration" ? `${value} ${t("min")}` :
                  key === "date" && /^\d{4}-\d{2}-\d{2}$/.test(String(value)) ?
                    new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-GB", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" }).format(new Date(`${value}T00:00:00Z`)) :
                  key === "total_price" ? new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US", { style: "currency", currency: "VND", maximumFractionDigits: 0 }).format(Number(value)) :
                  key === "status" ? t(String(value)) : String(value);
                return <div key={key} className="flex items-start justify-between gap-4 py-2 text-xs">
                  <dt className="shrink-0 text-ink-soft">{label}</dt>
                  <dd className="min-w-0 break-words text-right font-semibold">{display}</dd>
                </div>;
              })}
            </dl>
          </div>
        )}

        {!isLoading && suggestions.length > 0 && (
          <div aria-label={t("Nearest free times")} className="flex flex-wrap gap-2">
            {suggestions.map((slot) => (
              <button
                key={`${slot.date}-${slot.startTime}`}
                type="button"
                onClick={() => chooseSuggestion(slot)}
                className="min-h-11 rounded-[10px] border border-bronze bg-ivory px-3.5 py-1.5 text-left text-sm text-bronze-deep transition-colors hover:bg-bronze-soft"
              >
                <span className="block font-semibold">{slot.startTime}</span>
                <span className="block text-xs text-ink-soft">
                  {new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-GB", { weekday: "short", day: "2-digit", month: "2-digit", timeZone: "UTC" }).format(new Date(`${slot.date}T00:00:00Z`))}
                  {slot.therapists && slot.therapists.length > 0
                    ? ` · ${t("with {names}", { names: slot.therapists.slice(0, 2).join(", ") })}`
                    : ""}
                </span>
              </button>
            ))}
          </div>
        )}

        {isLoading && (
          <div className="flex items-start gap-2">
            <div
              className="rounded-2xl rounded-bl-sm bg-white px-3.5 py-2.5 text-sm text-ink-soft ring-1 ring-line"
              aria-live="polite"
            >
              <Loader2 className="inline animate-spin" size={16} aria-hidden="true" />
              <span className="ml-2">{t("Typing…")}</span>
            </div>
          </div>
        )}

        {pendingConfirmation && (
          <ConfirmationButtons
            onConfirm={() => confirm("yes")}
            onCancel={() => cancel("no")}
            disabled={isLoading}
          />
        )}

        {error && (
          <div
            role="alert"
            className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 ring-1 ring-red-200"
          >
            {t(error)}
          </div>
        )}
      </div>

      {/* Input */}
      <form
        onSubmit={handleSubmit}
        className="border-t border-line bg-ivory px-4 pb-3.5 pt-3"
        style={{ backgroundColor: "var(--card-bg, #FFFCF7)" }}
      >
        <div className="flex items-end gap-2">
          <label htmlFor="chat-input" className="sr-only">
            {t("Message")}</label>
          <textarea
            id="chat-input"
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            rows={1}
            disabled={isLoading}
            placeholder={
              isLoading ? t("Waiting for response…") : t("Type a message…")
            }
            className="min-h-11 flex-1 resize-none rounded-[10px] border border-line bg-white px-3.5 py-2.5 text-[15px] disabled:cursor-not-allowed disabled:bg-cream"
          />
          <button
            type="submit"
            disabled={!input.trim() || isLoading}
            className="h-11 rounded-[10px] bg-espresso px-4 text-sm font-semibold text-white transition-colors hover:bg-espresso-2 disabled:cursor-not-allowed disabled:bg-line disabled:text-ink-soft"
          >
            {t("Send")}</button>
        </div>
        <p className="mt-2 text-xs leading-snug text-ink-soft">
          {t("Times are checked again when you confirm, so a slot can change if someone books first.")}</p>
      </form>
    </div>
  );
}
