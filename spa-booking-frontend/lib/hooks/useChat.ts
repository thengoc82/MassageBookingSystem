"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import { v4 as uuidv4 } from "uuid";
import { useLocale } from "@/contexts/LocaleContext";

// Core data types
export type Citation = {
  url: string;
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  timestamp: string;
};

type ChatResponse = {
  success: boolean;
  session_id: string;
  message: string;
  phase?: string;
  data?: Record<string, unknown>;
  error?: string | null;
  booking_progress?: BookingProgress | null;
  choices?: ChatChoiceOption[];
};

export type ChatChoice =
  | { type: "branch"; branchId: number }
  | { type: "service"; courseId: number; duration: number; price?: number }
  | { type: "addon"; courseId: number; duration: number; price: number; action: "add" | "remove" }
  | { type: "date"; date: string }
  | { type: "time"; date: string; startTime: string }
  | { type: "guests"; numberOfPeople: number }
  | { type: "staff"; preferenceType: "no_preference" | "gender" | "specific"; preferenceValue?: number | "Male" | "Female" | null }
  | { type: "confirmation"; action: "confirm" | "change" | "cancel" };

export type ChatChoiceOption = ChatChoice & {
  label: string;
  selected?: boolean;
  address?: string;
  openTime?: string;
  closeTime?: string;
  courseName?: string;
  description?: string;
  fullDescription?: string;
  courseType?: "main" | "addon";
  disabled?: boolean;
  price?: number;
};

export type SlotSuggestion = {
  date: string;
  startTime: string;
  endTime: string;
  therapists?: string[];
};

export type BookingProgress = {
  active: boolean;
  stage: string | null;
  details: Partial<Record<
    "shop" | "service" | "add_ons" | "date" | "duration" | "people" | "time" |
    "time_preference" | "therapist" | "phone" | "booking_code" | "status" | "total_price", string | number
  >>;
  missing: string[];
  requires_confirmation: boolean;
};

const CHAT_API_ENDPOINT = `${process.env.NEXT_PUBLIC_CHATBOT_URL || ""}/chat`;

const sessionStorageKey = (userId: string | null) => `chatbot.session.v1:${userId ?? "guest"}`;

const getOrCreateSessionId = (userId: string | null): string => {
  if (typeof window === "undefined") return uuidv4();
  try {
    const key = sessionStorageKey(userId);
    const existing = window.sessionStorage.getItem(key);
    if (existing) return existing;
    const created = uuidv4();
    window.sessionStorage.setItem(key, created);
    return created;
  } catch {
    return uuidv4();
  }
};

/**
 * useChat
 *
 * Core hook for chatbot UI components. Manages session, message
 * history, network state, and API communication.
 *
 * It holds no business logic about the booking flow itself. That
 * responsibility stays on the backend. The hook just shuttles
 * text or typed choices to the backend, and renders server-provided
 * choices and booking progress.
 */
export const useChat = (userId: string | null) => {
  const { locale, t } = useLocale();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [choices, setChoices] = useState<ChatChoiceOption[]>([]);
  const requestInFlight = useRef(false);
  const previousUserId = useRef(userId);

  // An unguessable session ID is a short-lived bearer secret within this tab.
  const [sessionId, setSessionId] = useState<string>(() => getOrCreateSessionId(userId));

  // Confirmation state
  const [pendingConfirmation, setPendingConfirmation] = useState(false);
  const [bookingProgress, setBookingProgress] = useState<BookingProgress | null>(null);
  const [suggestions, setSuggestions] = useState<SlotSuggestion[]>([]);

  useEffect(() => {
    if (previousUserId.current === userId) return;
    previousUserId.current = userId;
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      setSessionId(getOrCreateSessionId(userId));
      setMessages([]);
      setBookingProgress(null);
      setPendingConfirmation(false);
      setChoices([]);
    });
    return () => { active = false; };
  }, [userId]);

  const addMessage = useCallback(
    (message: Omit<Message, "id" | "timestamp">) => {
      const newMessage: Message = {
        ...message,
        id: uuidv4(),
        timestamp: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, newMessage]);
    },
    []
  );

  const sendRequest = useCallback(
    async (request: { message: string } | { choice: ChatChoice }, display: string, isConfirmation = false) => {
      if (!sessionId || requestInFlight.current) return;
      requestInFlight.current = true;

      setIsLoading(true);
      setError(null);
      setSuggestions([]);
      if (!isConfirmation) {
        addMessage({ role: "user", content: display });
      }

      try {
        const response = await fetch(CHAT_API_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            session_id: sessionId,
            user_id: userId,
            ...request,
            locale,
          }),
        });

        if (!response.ok) {
          let errorDetail = `HTTP ${response.status}: Failed to get response`;
          try {
            const errData = await response.json();
            if (errData && errData.error) {
              errorDetail = errData.error;
            } else if (errData && errData.message) {
              errorDetail = errData.message;
            }
          } catch {
            // response was not JSON, use generic message
          }
          throw new Error(errorDetail);
        }

        const data: ChatResponse = await response.json();

        if (!data.success && data.error === "INVALID_CHOICE") {
          setError(data.message);
          setChoices(data.choices ?? []);
          return;
        }

        // Always display the message from the chatbot if it's a valid JSON response
        addMessage({
          role: "assistant",
          content: data.message,
        });

        const offered = data.data?.suggestions;
        setSuggestions(Array.isArray(offered) ? (offered as SlotSuggestion[]) : []);
        setChoices(data.choices ?? []);

        // The server owns the active draft. A missing or inactive progress
        // snapshot must clear the previous card, including after remount.
        setBookingProgress(
          data.booking_progress?.active && data.booking_progress.stage !== "complete"
            ? data.booking_progress : null
        );
        setPendingConfirmation(data.booking_progress?.requires_confirmation ?? false);
      } catch (err: unknown) {
        setChoices([]);
        const errorMessage =
          err instanceof Error
            ? err.message
            : `An unknown error occurred: ${String(err)}`;
        if (isConfirmation || pendingConfirmation) {
          const guidance = ("choice" in request && request.choice.type === "confirmation" && request.choice.action === "confirm") || /^(yes|y|confirm|book it)$/i.test(display.trim())
            ? t("I couldn't verify whether your booking was created. Please check your booking by phone before trying again.")
            : t("I couldn't verify your response. Please send another message to continue.");
          setPendingConfirmation(false);
          setBookingProgress(null);
          setError(guidance);
          addMessage({ role: "assistant", content: guidance });
          return;
        }
        setError(errorMessage);
        addMessage({
          role: "assistant",
          content: t("Sorry, I ran into a problem: {message}", { message: errorMessage }),
        });
      } finally {
        setIsLoading(false);
        requestInFlight.current = false;
      }
    },
    [addMessage, locale, pendingConfirmation, sessionId, t, userId]
  );

  const sendMessage = useCallback((text: string, isConfirmation = false) => {
    if (!text.trim()) return Promise.resolve();
    return sendRequest({ message: text }, text, isConfirmation);
  }, [sendRequest]);

  const sendChoice = useCallback((option: ChatChoiceOption) => {
    const { type } = option;
    const choice: ChatChoice = type === "branch" ? { type, branchId: option.branchId } :
      type === "service" ? { type, courseId: option.courseId, duration: option.duration, price: option.price } :
      type === "addon" ? { type, courseId: option.courseId, duration: option.duration, price: option.price, action: option.action } :
      type === "date" ? { type, date: option.date } :
      type === "time" ? { type, date: option.date, startTime: option.startTime } :
      type === "guests" ? { type, numberOfPeople: option.numberOfPeople } :
      type === "staff" ? { type, preferenceType: option.preferenceType, preferenceValue: option.preferenceValue ?? null } :
      { type: "confirmation", action: option.action };
    const display = option.type === "service" || option.type === "addon" ? `${option.type === "addon" && option.action === "remove" ? t("Remove") + " " : ""}${option.courseName} · ${option.label}` :
      option.type === "guests" ? `${option.numberOfPeople} ${t("guests")}` : t(option.label);
    return sendRequest({ choice }, display);
  }, [sendRequest, t]);

  const chooseSuggestion = useCallback(
    (slot: SlotSuggestion) => {
      sendChoice({ type: "time", date: slot.date, startTime: slot.startTime, label: slot.startTime });
    },
    [sendChoice]
  );

  const confirm = useCallback(
    (text: "yes" | "Yes") => {
      sendMessage(text, true);
    },
    [sendMessage]
  );

  const cancel = useCallback(
    (text: "no" | "No") => {
      sendMessage(text, true);
    },
    [sendMessage]
  );

  return {
    messages,
    input,
    setInput,
    sendMessage,
    isLoading,
    error,
    pendingConfirmation,
    bookingProgress,
    suggestions,
    chooseSuggestion,
    choices,
    sendChoice,
    confirm,
    cancel,
  };
};
