"use client";
import { useLocale } from "@/contexts/LocaleContext";

import { useEffect, useMemo, useRef, useState } from "react";
import { X, Loader2, Mic, MicOff, Volume2, VolumeX } from "lucide-react";
import { useChat, CHAT_BASE_URL } from "@/lib/hooks/useChat";
import { useSpeechInput, useSpeechOutput, useVoiceMessage } from "@/lib/hooks/useVoice";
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
  const [otpInput, setOtpInput] = useState("");
  const { user } = useAuth();
  const {
    sessionId,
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
    pendingPayment,
    syncPaymentStatus,
  } = useChat(user?.id ?? null);

  // Recording + server transcription is preferred; browser dictation is the fallback
  // (no API key on the server, or no MediaRecorder).
  const [serverStt, setServerStt] = useState(true);
  // Ask once whether the server can transcribe, so the first tap already uses the right mode.
  useEffect(() => {
    if (typeof fetch !== "function" || typeof MediaRecorder === "undefined") return;
    let active = true;
    fetch(`${CHAT_BASE_URL}/transcribe/status`)
      .then((response) => (response.ok ? response.json() : null))
      .then((body: { available?: boolean } | null) => { if (active && body && body.available === false) setServerStt(false); })
      .catch(() => {});
    return () => { active = false; };
  }, []);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const voiceIn = useSpeechInput(locale, setInput, (text) => { setInput(""); void sendMessage(text); });
  const voiceMsg = useVoiceMessage(
    CHAT_BASE_URL, sessionId, locale,
    (text) => { setVoiceNotice(null); void sendMessage(text); },
    (reason) => {
      if (reason === "unavailable") setServerStt(false);
      setVoiceNotice(t(
        reason === "denied" ? "Microphone access was blocked. Allow it in your browser to send voice messages." :
        reason === "empty" ? "I couldn't hear anything. Please try again." :
        reason === "unavailable" ? "Voice messages aren't available right now. Tap the microphone to dictate instead." :
        "I couldn't process that recording. Please try again."));
    },
  );
  const useRecorder = voiceMsg.supported && serverStt;
  const micSupported = useRecorder || voiceIn.supported;
  const micActive = useRecorder ? voiceMsg.status === "recording" : voiceIn.listening;
  const micBusy = voiceMsg.status === "transcribing";
  const onMic = () => {
    setVoiceNotice(null);
    if (useRecorder) { if (micActive) voiceMsg.stop(); else void voiceMsg.start(); return; }
    if (micActive) voiceIn.stop(); else voiceIn.start();
  };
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
  const summaryRef = useRef<HTMLDivElement>(null);
  const activeActionRef = useRef<HTMLElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const firstChoiceRef = useRef<HTMLButtonElement>(null);
  const [selectedDate, setSelectedDate] = useState("");
  const [editingDate, setEditingDate] = useState(false);
  const [packageDatePickerOpen, setPackageDatePickerOpen] = useState(false);
  const [expandedVisit, setExpandedVisit] = useState<object | null>(null);
  const [expandedDescriptions, setExpandedDescriptions] = useState<Record<number, boolean>>({});
  const selectingServices = bookingProgress?.active && bookingProgress.stage === "service";
  const visibleChoices = selectingServices ? choices : choices.filter((choice) =>
    choice.type !== "service" && choice.type !== "service_confirmation" &&
    !(choice.type === "addon" && !choices.some((item) => item.type === "addon_continue")));
  const packagePicker = choices.find((choice) => choice.type === "date_picker");
  const packageDateAllowed = (value: string) => {
    if (!value || !packagePicker || packagePicker.type !== "date_picker") return false;
    if (value < packagePicker.minDate) return false;
    return packagePicker.allowedWeekday == null || new Date(`${value}T12:00:00Z`).getUTCDay() === (packagePicker.allowedWeekday + 1) % 7;
  };

  // Auto-scroll to bottom whenever messages change
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, isLoading]);

  // Keep focus on input when window opens / after response
  useEffect(() => {
    if (!isLoading) {
      if (visibleChoices.length) firstChoiceRef.current?.focus();
      else inputRef.current?.focus();
    }
  }, [isLoading, choices, selectingServices, visibleChoices.length]);

  const serviceGroups = visibleChoices.filter((choice) => choice.type === "service")
    .reduce<Record<number, ChatChoiceOption[]>>((groups, choice) => {
      (groups[choice.courseId] ??= []).push(choice);
      return groups;
    }, {});
  const addonGroups = visibleChoices.filter((choice) => choice.type === "addon")
    .reduce<Record<number, ChatChoiceOption[]>>((groups, choice) => {
      (groups[choice.courseId] ??= []).push(choice);
      return groups;
    }, {});
  const otherChoices = visibleChoices.filter((choice) => choice.type !== "service" && choice.type !== "addon");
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
  const stageVisit = useMemo(() => ({ stage: bookingProgress?.stage }), [bookingProgress?.stage]);
  const showFullSummary = bookingProgress?.stage === "confirmation" || Boolean(bookingProgress?.active && expandedVisit === stageVisit);
  const addOnCount = String(bookingProgress?.details.add_ons || "").split(",").filter((name) => name.trim()).length;
  const compactSummary = [
    bookingProgress?.details.service || bookingProgress?.details.shop,
    addOnCount ? `+${addOnCount} ${t(addOnCount === 1 ? "add-on" : "add-ons")}` : null,
    bookingProgress?.details.duration ? `${bookingProgress.details.duration} ${t("min")}` : null,
  ].filter(Boolean).join(" · ");
  const nextAction = editingDate ? t("Choose a date") :
    bookingProgress?.stage === "shop" ? t("Choose a branch") :
    bookingProgress?.stage === "service" ? (
      bookingProgress.details.service && bookingProgress.details.duration
        ? t("Confirm services")
        : bookingProgress.details.service
          ? t("Choose a duration")
          : t("Choose services")
    ) :
    bookingProgress?.stage === "details" ? (
      bookingProgress.missing.includes("duration") ? t("Choose a duration") :
      bookingProgress.missing.includes("date") ? t("Choose a date") :
      bookingProgress.missing.includes("people") ? t("Choose guests") :
      bookingProgress.missing.includes("time") ? t("Choose a time") :
      bookingProgress.missing.includes("phone") ? t("Enter your phone number") : t("Enter booking details")) :
    bookingProgress?.stage === "time" ? t("Choose a time") :
    bookingProgress?.stage === "therapist" ? t("Choose a therapist") :
    bookingProgress?.stage === "contact" ? t("Enter your phone number") :
    bookingProgress?.stage === "verification" ? t("Enter verification code") :
    bookingProgress?.stage === "confirmation" ? t("Review your booking") :
    t("Check booking status");

  useEffect(() => {
    if (isLoading) return;
    const target = bookingProgress?.stage === "confirmation" ? summaryRef.current : activeActionRef.current;
    if (target && typeof target.scrollIntoView === "function") target.scrollIntoView({ block: "start" });
  }, [bookingProgress?.stage, showDatePicker, visibleChoices.length, suggestions.length, pendingConfirmation, isLoading]);

  const setActiveAction = (element: HTMLElement | null) => { activeActionRef.current = element; };
  const choiceLabel = (choice: ChatChoiceOption) =>
    choice.type === "guests" ? `${choice.numberOfPeople} ${t("guests")}` :
    choice.type === "time" ? choice.startTime :
    choice.type === "confirmation" || choice.type === "service_confirmation" || choice.type === "staff" ? t(choice.label) : choice.label;
  const choiceButton = (choice: ChatChoiceOption, index: number) => (
    <button
      key={`${choice.type}-${choice.label}-${index}`}
      ref={index === 0 ? firstChoiceRef : undefined}
      type="button"
      onClick={() => {
        if (choice.type === "date") setPackageDatePickerOpen(false);
        sendChoice(choice);
      }}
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

  const submitPackageDate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!packageDateAllowed(selectedDate) || isLoading) return;
    sendChoice({ type: "date", date: selectedDate, label: selectedDate });
    setPackageDatePickerOpen(false);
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
      className="flex h-[min(720px,calc(100vh-2rem))] w-[420px] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-2xl bg-[var(--card-bg,#FFFCF7)] shadow-2xl ring-1 ring-line"
    >
      {/* Header */}
      <div className="flex items-center gap-3 bg-[var(--color-espresso,#2B1E16)] py-3.5 pl-5 pr-2 text-white">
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
          <div ref={summaryRef} aria-label={t("Booking progress")} className="rounded-xl bg-white p-2.5 text-sm text-espresso ring-1 ring-line">
            <div className="flex items-center gap-2">
              <span data-testid="progress-step" aria-current="step" className="shrink-0 rounded-full bg-espresso px-2.5 py-1 text-xs font-semibold text-white">
                {t(bookingProgress.stage === "confirmation" ? "confirm details" : bookingProgress.stage || "details")}
              </span>
              <p className="min-w-0 flex-1 truncate text-xs font-medium text-espresso" title={nextAction}>
                {t("Next: {action}", { action: nextAction })}
              </p>
              {bookingProgress.stage !== "confirmation" && <button type="button"
                aria-expanded={showFullSummary} aria-controls="booking-summary-details"
                onClick={() => setExpandedVisit(showFullSummary ? null : stageVisit)}
                className="shrink-0 rounded-md px-1 py-1 text-xs font-semibold text-bronze-deep underline underline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-bronze-deep">
                {t(showFullSummary ? "Hide details" : "Show details")}
              </button>}
            </div>
            {compactSummary && <p className="mt-1.5 truncate text-xs text-ink-soft" title={compactSummary}>{compactSummary}</p>}
            {showFullSummary && <div id="booking-summary-details">
            <ol className="mt-2 flex flex-wrap gap-1.5" aria-label={t("Booking steps")}>
              {progressSteps.map((step, index) => {
                const current = bookingProgress.stage === step;
                const complete = index < progressSteps.indexOf(bookingProgress.stage || "");
                return <li key={step}
                  className={`rounded-full px-2 py-1 text-xs ${current ? "bg-espresso font-semibold text-white" : complete ? "bg-bronze-soft text-espresso" : "bg-cream text-ink-soft"}`}>
                  {complete ? "✓ " : ""}{t(step === "confirmation" ? "confirm details" : step)}
                </li>;
              })}
            </ol>
            {Object.keys(bookingProgress.details).length > 0 && <>
              {awaitingTime && <p className="mt-2 text-xs text-ink-soft">{t("Choose a time to check availability.")}</p>}
              <details className="mt-3" open={awaitingTime || bookingProgress.requires_confirmation || undefined}>
              <summary className="cursor-pointer font-semibold">{t(awaitingTime ? "Retained booking details" : "Current booking")}</summary>
              <dl className="mt-3 divide-y divide-line rounded-lg bg-cream px-3">
              {Object.entries(bookingProgress.details).map(([key, value]) => {
                const label = key === "total_price" ? t("Total price") :
                  key === "add_ons" ? t("Additional services (Add-ons)") :
                  key === "price_per_guest" ? t("Price per guest") :
                  key === "booking_code" ? t("booking code") :
                  key === "phone" ? t("Phone Number") :
                  key === "time" && bookingProgress.requires_confirmation ? t("Checked time") :
                  t(key.replaceAll("_", " "));
                const display = key === "phone" ? `••••${String(value).slice(-4)}` :
                  key === "duration" ? `${value} ${t("min")}` :
                  key === "date" && /^\d{4}-\d{2}-\d{2}$/.test(String(value)) ?
                    new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-GB", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" }).format(new Date(`${value}T00:00:00Z`)) :
                  key === "total_price" || key === "price_per_guest" ? new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US", { style: "currency", currency: "VND", maximumFractionDigits: 0 }).format(Number(value)) :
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
            </div>}
          </div>
        )}

        {showDatePicker && <form onSubmit={submitDate} aria-label={t("Booking date")}
          ref={setActiveAction}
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

        {packagePicker && packageDatePickerOpen && <form onSubmit={submitPackageDate} aria-label="Ngày bắt đầu gói"
          ref={setActiveAction} className="flex flex-wrap items-end gap-2 rounded-xl border border-line bg-white p-3">
          <label className="flex-1 text-sm font-medium text-espresso">Ngày bắt đầu
            <input type="date" required min={packagePicker.minDate} value={selectedDate}
              onChange={(event) => setSelectedDate(event.target.value)} disabled={isLoading}
              className="mt-1 block min-h-11 w-full rounded-lg border border-line bg-ivory px-3 text-espresso" />
          </label>
          <button type="submit" disabled={!packageDateAllowed(selectedDate) || isLoading}
            className="min-h-11 rounded-lg bg-espresso px-4 text-sm font-semibold text-white disabled:opacity-50">Chọn ngày</button>
          {packagePicker.allowedWeekday != null && <p className="w-full text-xs text-ink-soft">Chỉ chọn ngày trong tuần phù hợp với lịch gói.</p>}
        </form>}

        {visibleChoices.length > 0 && (
          <div ref={showDatePicker ? undefined : setActiveAction} aria-label={t("Booking choices")} className="space-y-2 rounded-xl border border-line bg-white p-2 sm:p-2.5">
            {Object.keys(serviceGroups).length > 0 && <section aria-label={t("Primary service")} className="space-y-1.5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-soft">{t("Primary service")}</h3>
              {Object.entries(serviceGroups).map(([courseId, options]) => (
                <div key={courseId} className={`rounded-md border px-2.5 py-2 ${options.some(option => option.selected) ? "border-bronze-deep bg-bronze-soft/40" : "border-line bg-cream"}`}>
                  <p className="min-w-0 break-words text-sm font-semibold leading-5 text-espresso">{options[0].courseName}</p>
                  {options[0].description && !expandedDescriptions[Number(courseId)] &&
                    <p className="mt-1 truncate text-xs leading-relaxed text-ink-soft" title={options[0].description}>{options[0].description}</p>}
                  {options[0].fullDescription && <details className="mt-1 text-xs leading-relaxed text-ink-soft"
                    onToggle={(event) => { const open = event.currentTarget.open; setExpandedDescriptions((current) => ({ ...current, [Number(courseId)]: open })); }}>
                    <summary className="cursor-pointer text-bronze-deep">{t("Details")}</summary>
                    <p className="mt-2 whitespace-normal break-words">{options[0].fullDescription}</p>
                  </details>}
                  <div className="mt-1 flex flex-wrap gap-1.5" role="group" aria-label={options[0].courseName}>
                    {options.map((option, index) => choiceButton(option, index))}
                  </div>
                </div>
              ))}
            </section>}
            {Object.keys(addonGroups).length > 0 && <section aria-label={t("Additional services (Add-ons)")} className="space-y-1.5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-soft">{t("Additional services (Add-ons)")}</h3>
              {choices.some((choice) => choice.type === "addon_continue") &&
                <p className="text-xs text-ink-soft">Dịch vụ thêm tính phí riêng; liệu trình chính đã bao gồm trong gói.</p>}
              {Object.values(addonGroups).some(options => options.some(option => option.disabled)) &&
                <p className="text-xs text-ink-soft">{t("Choose a primary service to add extras.")}</p>}
              {Object.entries(addonGroups).map(([courseId, options]) => (
                <div key={courseId} className={`rounded-md border px-2.5 py-2 ${options.some(option => option.selected) ? "border-bronze-deep bg-bronze-soft/40" : "border-line bg-cream"}`}>
                  <p className="min-w-0 break-words text-sm font-semibold leading-5 text-espresso">{options[0].courseName}</p>
                  {options[0].description && !expandedDescriptions[Number(courseId)] &&
                    <p className="mt-1 truncate text-xs leading-relaxed text-ink-soft" title={options[0].description}>{options[0].description}</p>}
                  {options[0].fullDescription && <details className="mt-1 text-xs leading-relaxed text-ink-soft"
                    onToggle={(event) => { const open = event.currentTarget.open; setExpandedDescriptions((current) => ({ ...current, [Number(courseId)]: open })); }}>
                    <summary className="cursor-pointer text-bronze-deep">{t("Details")}</summary>
                    <p className="mt-2 whitespace-normal break-words">{options[0].fullDescription}</p>
                  </details>}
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
                ) : choice.type === "package" ? (
                  <button key={`package-${choice.packageId}`} ref={index === 0 ? firstChoiceRef : undefined} type="button"
                    onClick={() => sendChoice(choice)} disabled={isLoading} aria-pressed={choice.selected ?? false}
                    className="min-h-11 w-full rounded-lg border border-bronze bg-ivory p-3 text-left text-sm text-espresso hover:bg-bronze-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-bronze-deep disabled:opacity-50">
                    <span className="block font-semibold">{choice.label}</span>
                    {choice.description && <span className="block text-xs text-ink-soft">{choice.description}</span>}
                  </button>
                ) : choice.type === "date_picker" ? (
                  <button key="package-date-picker" type="button" disabled={isLoading}
                    onClick={() => { setSelectedDate(""); setPackageDatePickerOpen(true); }}
                    className="min-h-11 rounded-[10px] border border-bronze bg-ivory px-3 py-2 text-sm text-bronze-deep">{choice.label}</button>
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

        {!isLoading && visibleChoices.length === 0 && suggestions.length > 0 && (
          <div ref={setActiveAction} aria-label={t("Nearest free times")} className="space-y-2">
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

        {bookingProgress?.active && bookingProgress.stage === "verification" && (
          <div ref={setActiveAction} className="rounded-xl border border-bronze/40 bg-white p-3 text-sm text-espresso">
            <p className="text-xs font-semibold text-espresso">{t("Verification code")}</p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <input
                type="text"
                inputMode="numeric"
                maxLength={6}
                aria-label={t("Verification code")}
                placeholder={t("6-digit code")}
                value={otpInput}
                onChange={(e) => setOtpInput(e.target.value.replace(/\D/g, "").slice(0, 6))}
                disabled={isLoading}
                className="w-32 rounded-lg border border-line bg-cream px-3 py-2 text-center font-mono text-sm tracking-widest text-espresso"
              />
              <button
                type="button"
                disabled={isLoading || otpInput.length !== 6}
                onClick={() => {
                  const code = otpInput;
                  setOtpInput("");
                  sendMessage(code);
                }}
                className="inline-flex min-h-9 items-center rounded-lg bg-espresso px-3 py-1.5 text-xs font-semibold text-white hover:bg-espresso-2 disabled:cursor-not-allowed disabled:bg-line disabled:text-ink-soft"
              >
                {t("Confirm code")}
              </button>
              <button
                type="button"
                disabled={isLoading}
                onClick={() => sendMessage(locale === "vi" ? "gửi lại mã" : "resend code")}
                className="inline-flex min-h-9 items-center rounded-lg border border-line px-3 py-1.5 text-xs font-semibold text-espresso hover:bg-cream disabled:opacity-50"
              >
                {t("Resend code")}
              </button>
            </div>
          </div>
        )}

        {pendingConfirmation && !choices.some((choice) => choice.type === "confirmation") && (
          <div ref={setActiveAction}><ConfirmationButtons
            onConfirm={() => confirm("yes")}
            onCancel={() => cancel("no")}
            disabled={isLoading}
          /></div>
        )}

        {pendingPayment && (
          <div aria-label={t("Bank transfer payment")} className="rounded-xl border border-bronze/40 bg-white p-3 text-sm text-espresso">
            <p className="text-[11px] font-bold uppercase tracking-wider text-bronze-deep">
              {t("SePay bank transfer")}
            </p>
            <p className="mt-1 font-semibold">
              {pendingPayment.bookingCode} · {t(pendingPayment.status)}
            </p>
            {typeof pendingPayment.totalAmount === "number" && (
              <p className="text-xs text-ink-soft">
                {t("Total price")}: {new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US", { style: "currency", currency: pendingPayment.currency || "VND", maximumFractionDigits: 0 }).format(pendingPayment.totalAmount)}
              </p>
            )}
            {pendingPayment.transactionRef && (
              <p className="text-xs text-ink-soft">
                {t("Transfer note")}: <span className="font-mono font-semibold text-espresso">{pendingPayment.transactionRef}</span>
              </p>
            )}
            {pendingPayment.status === "PENDING_PAYMENT" && (
              <p className="mt-1 text-xs text-ink-soft">
                {t("Scan the QR code or complete the bank transfer on the payment page within 10 minutes.")}
              </p>
            )}
            <div className="mt-2.5 flex flex-wrap gap-2">
              {pendingPayment.status === "PENDING_PAYMENT" && (
                <a
                  href={pendingPayment.invoiceUrl}
                  className="inline-flex min-h-9 items-center rounded-lg bg-espresso px-3 py-1.5 text-xs font-semibold text-white hover:bg-espresso-2"
                >
                  {pendingPayment.kind === "package" ? t("Pay now") : t("Proceed to Payment")}
                </a>
              )}
              <button
                type="button"
                onClick={() => void syncPaymentStatus?.()}
                className="inline-flex min-h-9 items-center rounded-lg border border-bronze px-3 py-1.5 text-xs font-semibold text-bronze-deep hover:bg-bronze-soft"
              >
                {t("Refresh payment status")}
              </button>
            </div>
          </div>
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
        className="border-t border-line bg-[var(--card-bg,#FFFCF7)] px-4 pb-3.5 pt-3"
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
              isLoading ? t("Waiting for response…") : micBusy ? t("Transcribing…") : micActive ? t("Listening…") : t("Type a message…")
            }
            className="min-h-11 flex-1 resize-none rounded-[10px] border border-line bg-white px-3.5 py-2.5 text-[0.9375rem] disabled:cursor-not-allowed disabled:bg-cream"
          />
          {micSupported && <button
            type="button"
            onClick={onMic}
            disabled={isLoading || micBusy}
            aria-pressed={micActive}
            aria-label={t(micActive ? "Stop listening" : "Speak your message")}
            className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-[10px] border transition-colors disabled:opacity-50 ${micActive ? "border-booked bg-booked-soft text-booked-deep" : "border-line bg-white text-espresso hover:bg-bronze-soft"}`}
          >
            {micBusy ? <Loader2 size={20} className="animate-spin" aria-hidden="true" /> :
              micActive ? <MicOff size={20} aria-hidden="true" /> : <Mic size={20} aria-hidden="true" />}
          </button>}
          <button
            type="submit"
            disabled={!input.trim() || isLoading}
            className="h-11 rounded-[10px] bg-espresso px-4 text-sm font-semibold text-white transition-colors hover:bg-espresso-2 disabled:cursor-not-allowed disabled:bg-line disabled:text-ink-soft"
          >
            {t("Send")}</button>
        </div>
        {useRecorder && voiceMsg.status === "recording" && <div role="status" aria-label={t("Recording")}
          className="mb-2 flex items-center gap-2 rounded-[10px] bg-booked-soft px-3 py-2 text-xs text-booked-deep">
          <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 animate-pulse rounded-full bg-booked-deep" />
          <span className="tabular-nums">{Math.floor(voiceMsg.elapsed / 60)}:{String(voiceMsg.elapsed % 60).padStart(2, "0")}</span>
          <span aria-hidden="true" className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/70">
            <span className="block h-full rounded-full bg-booked-deep transition-[width] duration-100" style={{ width: `${Math.round(voiceMsg.level * 100)}%` }} />
          </span>
          <button type="button" onClick={voiceMsg.cancel} className="font-semibold underline">{t("Cancel")}</button>
        </div>}
        {voiceNotice && <p role="status" className="mt-2 text-xs leading-snug text-booked-deep">{voiceNotice}</p>}
        <p className="mt-2 text-xs leading-snug text-ink-soft">
          {t("Times are checked again when you confirm, so a slot can change if someone books first.")}</p>
      </form>
    </div>
  );
}
