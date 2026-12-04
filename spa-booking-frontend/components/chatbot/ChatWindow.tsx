"use client";
import { useLocale } from "@/contexts/LocaleContext";

import { useEffect, useRef, useState } from "react";
import { X, Loader2, Mic, MicOff, Volume2, VolumeX } from "lucide-react";
import { useChat } from "@/lib/hooks/useChat";
import { useSpeechInput, useSpeechOutput } from "@/lib/hooks/useVoice";
import type { ChatChoiceOption } from "@/lib/hooks/useChat";
import { useAuth } from "@/contexts/AuthContext";
import ChatMessage from "./ChatMessage";
import ConfirmationButtons from "./ConfirmationButtons";

type Props = {
  onClose: () => void;
};

const bookingToday = () => {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date());
  const value = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  return `${value.year}-${value.month}-${value.day}`;
};

/**
 * ChatWindow
 *
 * Renders chat history, server-provided booking choices and progress,
 * and the text input while the backend owns the conversation flow.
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
    choices = [],
    sendChoice,
    chooseSuggestion,
    confirm,
    cancel,
  } = useChat(user?.id ?? null);

  const voiceIn = useSpeechInput(locale, setInput);
  const voiceOut = useSpeechOutput(locale);
  const lastSpoken = useRef<string | null>(messages[messages.length - 1]?.id ?? null);

  // Read new assistant replies aloud (never the history that was already there when the window opened).
  useEffect(() => {
    const last = messages[messages.length - 1];
    if (!last || last.id === lastSpoken.current) return;
    lastSpoken.current = last.id;
    if (voiceOut.enabled && last.role === "assistant") voiceOut.speak(last.content);
  }, [messages, voiceOut]);

  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const firstChoiceRef = useRef<HTMLButtonElement>(null);
  const [selectedDate, setSelectedDate] = useState("");
  const [editingDate, setEditingDate] = useState(false);

  // Auto-scroll to bottom whenever messages change
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, isLoading]);

  // Keep focus on input when window opens / after response
  useEffect(() => {
    if (!isLoading) {
      if (choices.length) firstChoiceRef.current?.focus();
      else inputRef.current?.focus();
    }
  }, [isLoading, choices]);

  const serviceGroups = choices.filter((choice) => choice.type === "service")
    .reduce<Record<number, ChatChoiceOption[]>>((groups, choice) => {
      (groups[choice.courseId] ??= []).push(choice);
      return groups;
    }, {});
  const addonGroups = choices.filter((choice) => choice.type === "addon")
    .reduce<Record<number, ChatChoiceOption[]>>((groups, choice) => {
      (groups[choice.courseId] ??= []).push(choice);
      return groups;
    }, {});
  const otherChoices = choices.filter((choice) => choice.type !== "service" && choice.type !== "addon");
  const timeChoices = Array.from(otherChoices.filter((choice): choice is ChatChoiceOption & { type: "time"; date: string; startTime: string } => choice.type === "time")
    .reduce((unique, choice) => {
      const key = `${choice.date}-${choice.startTime}`;
      if (!unique.has(key) || choice.selected) unique.set(key, choice);
      return unique;
    }, new Map<string, ChatChoiceOption & { type: "time"; date: string; startTime: string }>()).values());
  const regularChoices = otherChoices.filter((choice) => choice.type !== "time");
  const timeChoicesByDate = timeChoices.reduce<Record<string, typeof timeChoices>>((groups, choice) => {
    (groups[choice.date] ??= []).push(choice);
    return groups;
  }, {});
  const suggestionsByDate = Array.from(new Map(suggestions.map((slot) => [`${slot.date}-${slot.startTime}`, slot])).values())
    .reduce<Record<string, typeof suggestions>>((groups, slot) => {
      (groups[slot.date] ??= []).push(slot);
      return groups;
    }, {});
  const timeGroups = [
    { label: t("Morning"), matches: (hour: number) => hour < 12 },
    { label: t("Afternoon"), matches: (hour: number) => hour >= 12 && hour < 18 },
    { label: t("Evening"), matches: (hour: number) => hour >= 18 },
  ];
  const progressSteps = ["shop", "service", "details", "time", "therapist", "contact", "confirmation", "verification"];
  const awaitingTime = bookingProgress?.stage === "time" && bookingProgress.missing.includes("time");
  const needsDate = bookingProgress?.active && bookingProgress.stage === "details"
    && bookingProgress.missing.includes("date") && bookingProgress.details.duration;
  const showDatePicker = needsDate || (bookingProgress?.active && editingDate);
  const choiceLabel = (choice: ChatChoiceOption) =>
    choice.type === "guests" ? `${choice.numberOfPeople} ${t("guests")}` :
    choice.type === "time" ? choice.startTime :
    choice.type === "confirmation" || choice.type === "staff" ? t(choice.label) : choice.label;
  const choiceButton = (choice: ChatChoiceOption, index: number) => (
    <button
      key={`${choice.type}-${choice.label}-${index}`}
      ref={index === 0 ? firstChoiceRef : undefined}
      type="button"
      onClick={() => sendChoice(choice)}
      disabled={isLoading || choice.disabled}
      aria-pressed={choice.selected ?? false}
      aria-label={choice.type === "addon" ? `${choice.action === "remove" ? t("Remove") : t("Add")} ${choice.courseName}, ${choiceLabel(choice)}` : choice.type === "service" ? `${choice.courseName}, ${choiceLabel(choice)}` : choiceLabel(choice)}
      className={`${choice.type === "service" || choice.type === "addon" ? "min-h-9 rounded-md px-2.5 py-1 text-xs sm:text-sm" : "min-h-11 rounded-[10px] px-3 py-2 text-sm"} border text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-bronze-deep disabled:cursor-not-allowed disabled:opacity-50 ${choice.selected ? "border-bronze-deep bg-bronze-soft font-semibold" : "border-bronze bg-ivory text-bronze-deep hover:bg-bronze-soft"}`}
    >
      {choiceLabel(choice)}
    </button>
  );

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || isLoading) return;
    sendMessage(input);
    setInput("");
  };

  const submitDate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDate || selectedDate < bookingToday() || isLoading) return;
    const previousDate = bookingProgress?.details.date;
    sendMessage(previousDate ? `${locale === "vi" ? "đổi ngày sang" : "change date to"} ${selectedDate}` : selectedDate);
    setEditingDate(false);
    setSelectedDate("");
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
          <p className="text-[0.8125rem] text-bronze-soft">{t("Usually answers within a few seconds")}</p>
        </div>
        {voiceOut.supported && <button
          type="button"
          onClick={voiceOut.toggle}
          aria-pressed={voiceOut.enabled}
          aria-label={t(voiceOut.enabled ? "Stop reading replies aloud" : "Read replies aloud")}
          className="flex h-11 w-11 items-center justify-center rounded-[10px] transition-colors hover:bg-espresso-2"
        >
          {voiceOut.enabled ? <Volume2 size={20} aria-hidden="true" /> : <VolumeX size={20} aria-hidden="true" />}
        </button>}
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
        role="log"
        aria-live="polite"
        className="flex-1 space-y-3 overflow-y-auto bg-cream px-4 py-5"
        style={{ backgroundColor: "var(--color-cream, #F8F2E9)" }}
      >
        {messages.length === 0 && (
          <div className="flex items-start">
            <div className="max-w-[88%] rounded-2xl rounded-bl-sm bg-white px-3.5 py-2.5 text-[0.9375rem] leading-relaxed text-espresso ring-1 ring-line">
              {t("Hi, I can help you book a massage, look up a booking, or answer a question. What would you like to do?")}</div>
          </div>
        )}

        {messages.map((m) => (
          <ChatMessage key={m.id} message={m} />
        ))}

        {bookingProgress?.active && bookingProgress.stage !== "complete" && (
          <div aria-label={t("Booking progress")} className="rounded-xl bg-white p-3 text-sm text-espresso ring-1 ring-line">
            <div className="flex items-baseline justify-between gap-3">
              <p className="font-semibold">{t("Booking progress")}</p>
              <p className="text-xs text-ink-soft" data-testid="progress-step" aria-current="step">
                {t("Step {current} of {total}", { current: Math.max(1, progressSteps.indexOf(bookingProgress.stage || "") + 1), total: progressSteps.length })}
                {" · "}{t(bookingProgress.stage === "confirmation" ? "confirm details" : bookingProgress.stage || "")}
              </p>
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-cream" role="progressbar" aria-label={t("Booking steps")}
              aria-valuemin={1} aria-valuemax={progressSteps.length} aria-valuenow={Math.max(1, progressSteps.indexOf(bookingProgress.stage || "") + 1)}>
              <div className="h-full rounded-full bg-bronze" style={{ width: `${Math.max(1, progressSteps.indexOf(bookingProgress.stage || "") + 1) / progressSteps.length * 100}%` }} />
            </div>
            {Object.keys(bookingProgress.details).length > 0 && <>
              {awaitingTime && <p className="mt-2 text-xs text-ink-soft">{t("Choose a time to check availability.")}</p>}
              <details className="mt-3" open={awaitingTime || bookingProgress.requires_confirmation || undefined}>
              <summary className="cursor-pointer font-semibold">{t(awaitingTime ? "Retained booking details" : "Current booking")}</summary>
              <dl className="mt-3 divide-y divide-line rounded-lg bg-cream px-3">
              {Object.entries(bookingProgress.details).map(([key, value]) => {
                const label = key === "total_price" ? t("Total price") :
                  key === "add_ons" ? t("Additional services (Add-ons)") :
                  key === "booking_code" ? t("booking code") :
                  key === "phone" ? t("Phone Number") :
                  key === "time" && bookingProgress.requires_confirmation ? t("Checked time") :
                  t(key.replaceAll("_", " "));
                const display = key === "phone" ? `••••${String(value).slice(-4)}` :
                  key === "duration" ? `${value} ${t("min")}` :
                  key === "date" && /^\d{4}-\d{2}-\d{2}$/.test(String(value)) ?
                    new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-GB", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" }).format(new Date(`${value}T00:00:00Z`)) :
                  key === "total_price" ? new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US", { style: "currency", currency: "VND", maximumFractionDigits: 0 }).format(Number(value)) :
                  key === "status" || key === "therapist" ? t(String(value)) : String(value);
                return <div key={key} className="flex items-start justify-between gap-4 py-2 text-xs">
                  <dt className="shrink-0 text-ink-soft">
                    {label}
                    {(key === "shop" || key === "service" || key === "date" || key === "therapist") && <button type="button" disabled={isLoading}
                      onClick={() => {
                        if (key === "date") {
                          setSelectedDate(String(value));
                          setEditingDate(true);
                        } else sendMessage(locale === "vi"
                          ? key === "shop" ? "đổi chi nhánh" : key === "service" ? "đổi dịch vụ" : "đổi nhân viên"
                          : key === "shop" ? "change branch" : key === "service" ? "change service" : "change therapist");
                      }}
                      className="ml-2 text-bronze-deep underline disabled:opacity-50"
                      aria-label={t(key === "shop" ? "Change branch" : key === "service" ? "Change service" : key === "date" ? "Change date" : "Change staff")}>
                      {t("Change")}
                    </button>}
                  </dt>
                  <dd className="min-w-0 break-words text-right font-semibold">{display}</dd>
                </div>;
              })}
              </dl>
              </details>
            </>}
          </div>
        )}

        {showDatePicker && <form onSubmit={submitDate} aria-label={t("Booking date")}
          className="flex flex-wrap items-end gap-2 rounded-xl border border-line bg-white p-3">
          <label className="flex-1 text-sm font-medium text-espresso">
            {t("Date")}
            <input type="date" required min={bookingToday()} value={selectedDate}
              onChange={(event) => setSelectedDate(event.target.value)} disabled={isLoading}
              className="mt-1 block min-h-11 w-full rounded-lg border border-line bg-ivory px-3 text-espresso disabled:opacity-50" />
          </label>
          <button type="submit" disabled={!selectedDate || selectedDate < bookingToday() || isLoading}
            className="min-h-11 rounded-lg bg-espresso px-4 text-sm font-semibold text-white disabled:opacity-50">
            {t("Choose date")}
          </button>
        </form>}

        {choices.length > 0 && (
          <div aria-label={t("Booking choices")} className="space-y-2 rounded-xl border border-line bg-white p-2 sm:p-2.5">
            {Object.keys(serviceGroups).length > 0 && <section aria-label={t("Primary service")} className="space-y-1.5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-soft">{t("Primary service")}</h3>
              {Object.entries(serviceGroups).map(([courseId, options]) => (
                <div key={courseId} className={`rounded-md border px-2.5 py-2 ${options.some(option => option.selected) ? "border-bronze-deep bg-bronze-soft/40" : "border-line bg-cream"}`}>
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="min-w-0 text-sm font-semibold leading-5 text-espresso">{options[0].courseName}</p>
                    {options[0].fullDescription && <details className="shrink-0 text-xs text-ink-soft"><summary className="cursor-pointer text-bronze-deep">{t("Details")}</summary><p className="pt-1">{options[0].fullDescription}</p></details>}
                  </div>
                  {options[0].description && <p className="truncate text-xs leading-4 text-ink-soft" title={options[0].description}>{options[0].description}</p>}
                  <div className="mt-1 flex flex-wrap gap-1.5" role="group" aria-label={options[0].courseName}>
                    {options.map((option, index) => choiceButton(option, index))}
                  </div>
                </div>
              ))}
            </section>}
            {Object.keys(addonGroups).length > 0 && <section aria-label={t("Additional services (Add-ons)")} className="space-y-1.5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-soft">{t("Additional services (Add-ons)")}</h3>
              {Object.values(addonGroups).some(options => options.some(option => option.disabled)) &&
                <p className="text-xs text-ink-soft">{t("Choose a primary service to add extras.")}</p>}
              {Object.entries(addonGroups).map(([courseId, options]) => (
                <div key={courseId} className={`rounded-md border px-2.5 py-2 ${options.some(option => option.selected) ? "border-bronze-deep bg-bronze-soft/40" : "border-line bg-cream"}`}>
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="min-w-0 text-sm font-semibold leading-5 text-espresso">{options[0].courseName}</p>
                    {options[0].fullDescription && <details className="shrink-0 text-xs text-ink-soft"><summary className="cursor-pointer text-bronze-deep">{t("Details")}</summary><p className="pt-1">{options[0].fullDescription}</p></details>}
                  </div>
                  {options[0].description && <p className="truncate text-xs leading-4 text-ink-soft" title={options[0].description}>{options[0].description}</p>}
                  <div className="mt-1 flex flex-wrap gap-1.5" role="group" aria-label={options[0].courseName}>
                    {options.map((option, index) => choiceButton(option, index))}
                  </div>
                </div>
              ))}
            </section>}
            {regularChoices.length > 0 && (
              <div className="flex flex-wrap gap-2" role="group" aria-label={t("Available choices")}>
                {regularChoices.map((choice, index) => choice.type === "branch" ? (
                  <button key={choice.branchId} ref={index === 0 ? firstChoiceRef : undefined} type="button"
                    onClick={() => sendChoice(choice)} disabled={isLoading} aria-pressed={choice.selected ?? false}
                    className="min-h-11 w-full rounded-lg border border-bronze bg-ivory p-3 text-left text-sm text-espresso hover:bg-bronze-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-bronze-deep disabled:opacity-50">
                    <span className="block font-semibold">{choice.label}</span>
                    {choice.openTime && choice.closeTime && <span className="block text-xs text-ink-soft">{choice.openTime}–{choice.closeTime}</span>}
                  </button>
                ) : choiceButton(choice, index))}
              </div>
            )}
            {timeChoices.length > 0 && (
              <div className="space-y-2" aria-label={t("Available times")}>
                {Object.entries(timeChoicesByDate).map(([day, dayChoices]) => <div key={day} className="space-y-2">
                  {day !== bookingProgress?.details.date && <p className="text-sm font-semibold text-espresso">{day}</p>}
                  {timeGroups.map((group) => {
                    const entries = dayChoices.filter((choice) => group.matches(Number(choice.startTime.slice(0, 2))));
                    return entries.length ? <div key={group.label} role="group" aria-label={group.label}>
                      <p className="mb-1 text-xs font-semibold text-ink-soft">{group.label}</p>
                      <div className="flex flex-wrap gap-2">{entries.map((choice, index) => choiceButton(choice, index))}</div>
                    </div> : null;
                  })}
                </div>)}
              </div>
            )}
          </div>
        )}

        {!isLoading && choices.length === 0 && suggestions.length > 0 && (
          <div aria-label={t("Nearest free times")} className="space-y-2">
            {Object.entries(suggestionsByDate).map(([day, daySuggestions]) => <div key={day} className="space-y-2">
              {day !== bookingProgress?.details.date && <p className="text-sm font-semibold text-espresso">{day}</p>}
              <div className="flex flex-wrap gap-2">{daySuggestions.map((slot) => (
                <button
                  key={`${slot.date}-${slot.startTime}`}
                  type="button"
                  onClick={() => chooseSuggestion(slot)}
                  className="min-h-11 rounded-[10px] border border-bronze bg-ivory px-3.5 py-1.5 text-left text-sm text-bronze-deep transition-colors hover:bg-bronze-soft"
                >
                  <span className="block font-semibold">{slot.startTime}</span>
                  {slot.therapists && slot.therapists.length > 0 && <span className="block text-xs text-ink-soft">
                    {t("with {names}", { names: slot.therapists.slice(0, 2).join(", ") })}
                  </span>}
                </button>
              ))}</div>
            </div>)}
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

        {pendingConfirmation && !choices.some((choice) => choice.type === "confirmation") && (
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
              isLoading ? t("Waiting for response…") : voiceIn.listening ? t("Listening…") : t("Type a message…")
            }
            className="min-h-11 flex-1 resize-none rounded-[10px] border border-line bg-white px-3.5 py-2.5 text-[0.9375rem] disabled:cursor-not-allowed disabled:bg-cream"
          />
          {voiceIn.supported && <button
            type="button"
            onClick={voiceIn.listening ? voiceIn.stop : voiceIn.start}
            disabled={isLoading}
            aria-pressed={voiceIn.listening}
            aria-label={t(voiceIn.listening ? "Stop listening" : "Speak your message")}
            className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-[10px] border transition-colors disabled:opacity-50 ${voiceIn.listening ? "border-booked bg-booked-soft text-booked-deep" : "border-line bg-white text-espresso hover:bg-bronze-soft"}`}
          >
            {voiceIn.listening ? <MicOff size={20} aria-hidden="true" /> : <Mic size={20} aria-hidden="true" />}
          </button>}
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
