"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import { v4 as uuidv4 } from "uuid";
import { useLocale } from "@/contexts/LocaleContext";
import { api, saveCustomerBookingAccess, savePaymentToken } from "@/lib/api";

export interface PendingChatPayment {
  kind?: "booking" | "package";
  bookingId?: number;
  packageId?: number;
  bookingCode: string;
  status: string;
  totalAmount?: number;
  currency?: string;
  invoiceUrl: string;
  paymentStatus?: string;
  transactionRef?: string;
  expiresAt?: string;
}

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
  | { type: "service_confirmation" }
  | { type: "date"; date: string }
  | { type: "time"; date: string; startTime: string }
  | { type: "guests"; numberOfPeople: number }
  | { type: "staff"; preferenceType: "no_preference" | "gender" | "specific"; preferenceValue?: number | "Male" | "Female" | null }
  | { type: "booking"; bookingId: number }
  | { type: "package"; packageId: number }
  | { type: "treatment"; courseId: number }
  | { type: "addon_continue" }
  | { type: "payment_method"; method: "qr" | "cash" }
  | { type: "confirmation"; action: "confirm" | "change" | "cancel" };

export type ChatChoiceOption = (ChatChoice | { type: "date_picker"; minDate: string; allowedWeekday?: number | null }) & {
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
  packageId?: number;
  method?: "qr" | "cash";
  bookingId?: number;
  bookingCode?: string;
  shopName?: string;
  status?: string;
  services?: string[];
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
    "time_preference" | "therapist" | "phone" | "booking_code" | "status" | "total_price" | "price_per_guest", string | number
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
export const CHAT_BASE_URL = process.env.NEXT_PUBLIC_CHATBOT_URL || "";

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
  const [pendingPayment, setPendingPayment] = useState<PendingChatPayment | null>(null);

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
            } else if (errData && errData.detail) {
              errorDetail = typeof errData.detail === "string"
                ? errData.detail
                : `HTTP ${response.status}: Invalid request`;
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
        const rawData = data.data as Record<string, unknown> | undefined;
        if (rawData && typeof rawData.bookingId === "number" && rawData.status === "PENDING_PAYMENT") {
          if (typeof rawData.paymentToken === "string") {
            savePaymentToken(rawData.bookingId, rawData.paymentToken);
          }
          const hold = rawData.hold as { expiresAt?: string } | undefined;
          const payment = rawData.payment as { status?: string; expiresAt?: string; transactionRef?: string } | undefined;
          setPendingPayment({
            kind: "booking",
            bookingId: rawData.bookingId,
            bookingCode: String(rawData.bookingCode || ""),
            status: String(rawData.status),
            totalAmount: typeof rawData.totalAmount === "number" ? rawData.totalAmount : undefined,
            currency: typeof rawData.currency === "string" ? rawData.currency : "VND",
            invoiceUrl: typeof rawData.invoiceUrl === "string" ? rawData.invoiceUrl : `/bookings/${rawData.bookingId}/pay`,
            paymentStatus: payment?.status,
            transactionRef: typeof payment?.transactionRef === "string" ? payment.transactionRef : undefined,
            expiresAt: hold?.expiresAt || payment?.expiresAt,
          });
        } else if (
          rawData &&
          rawData.kind === "package" &&
          typeof rawData.packageId === "number" &&
          rawData.paymentMethod === "qr" &&
          typeof rawData.invoiceUrl === "string"
        ) {
          if (typeof rawData.phoneNumber === "string" && typeof rawData.accessToken === "string") {
            saveCustomerBookingAccess(rawData.phoneNumber, rawData.accessToken);
          }
          const payment = rawData.payment as { status?: string; expiresAt?: string; transactionRef?: string } | undefined;
          setPendingPayment({
            kind: "package",
            packageId: rawData.packageId,
            bookingCode: String(rawData.packageCode || ""),
            status: String(rawData.status || "PENDING_PAYMENT"),
            totalAmount: typeof rawData.totalAmount === "number" ? rawData.totalAmount : undefined,
            currency: typeof rawData.currency === "string" ? rawData.currency : "VND",
            invoiceUrl: rawData.invoiceUrl,
            paymentStatus: payment?.status,
            transactionRef: typeof payment?.transactionRef === "string" ? payment.transactionRef : undefined,
            expiresAt: payment?.expiresAt,
          });
        } else if (rawData && rawData.kind === "package") {
          setPendingPayment(null);
        }
      } catch (err: unknown) {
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
    if (option.type === "date_picker") return Promise.resolve();
    const { type } = option;
    const choice: ChatChoice = type === "branch" ? { type, branchId: option.branchId } :
      type === "service" ? { type, courseId: option.courseId, duration: option.duration, price: option.price } :
      type === "addon" ? { type, courseId: option.courseId, duration: option.duration, price: option.price, action: option.action } :
      type === "service_confirmation" ? { type } :
      type === "date" ? { type, date: option.date } :
      type === "time" ? { type, date: option.date, startTime: option.startTime } :
      type === "guests" ? { type, numberOfPeople: option.numberOfPeople } :
      type === "staff" ? { type, preferenceType: option.preferenceType, preferenceValue: option.preferenceValue ?? null } :
      type === "booking" ? { type, bookingId: option.bookingId } :
      type === "package" ? { type, packageId: option.packageId } :
      type === "treatment" ? { type, courseId: option.courseId } :
      type === "addon_continue" ? { type } :
      type === "payment_method" ? { type, method: option.method } :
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

  const syncPaymentStatus = useCallback(async () => {
    if (!pendingPayment) return;
    try {
      if (pendingPayment.kind === "package" && typeof pendingPayment.packageId === "number") {
        const res = await api.packages.getPayment(pendingPayment.packageId);
        const invoice = res.data || res;
        const pkgStatus = invoice.package?.status || pendingPayment.status;
        const nextPayStatus = invoice.payment?.status || pendingPayment.paymentStatus;
        const nextStatus = pkgStatus === "active" || nextPayStatus === "PAID" ? "CONFIRMED" : pendingPayment.status;
        setPendingPayment((current) => current ? { ...current, status: nextStatus, paymentStatus: nextPayStatus } : null);
        if (pkgStatus === "active" || nextPayStatus === "PAID") {
          addMessage({
            role: "assistant",
            content: t("Payment received. Your package is now active."),
          });
        }
        return;
      }
      if (typeof pendingPayment.bookingId !== "number") return;
      const res = await api.bookings.getPayment(pendingPayment.bookingId);
      const invoice = res.data || res;
      const nextStatus = invoice.booking?.status || pendingPayment.status;
      const nextPayStatus = invoice.payment?.status || pendingPayment.paymentStatus;
      setPendingPayment((current) => current ? { ...current, status: nextStatus, paymentStatus: nextPayStatus } : null);
      if (nextStatus === "CONFIRMED" || nextPayStatus === "PAID") {
        addMessage({
          role: "assistant",
          content: t("Payment confirmed for booking {code}. Status: CONFIRMED.", { code: pendingPayment.bookingCode }),
        });
      } else if (nextStatus === "EXPIRED" || nextPayStatus === "EXPIRED") {
        addMessage({
          role: "assistant",
          content: t("The reservation hold for {code} expired. Please choose another available time.", { code: pendingPayment.bookingCode }),
        });
      }
    } catch { /* Keep current state if refresh fails. */ }
  }, [addMessage, pendingPayment, t]);

  return {
    sessionId,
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
    pendingPayment,
    syncPaymentStatus,
  };
};
