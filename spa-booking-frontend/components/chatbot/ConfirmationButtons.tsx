"use client";
import { useLocale } from "@/contexts/LocaleContext";

import { Check } from "lucide-react";

type Props = {
  onConfirm: () => void;
  onCancel: () => void;
  disabled?: boolean;
};

/**
 * ConfirmationButtons
 *
 * Renders inline Confirm/Cancel buttons used whenever the chatbot
 * asks the user to approve an action (booking, modification,
 * cancellation). Sends a plain-text reply to the backend — the server
 * remains the source of truth for the confirmation flow.
 */
export default function ConfirmationButtons({
  onConfirm,
  onCancel,
  disabled,
}: Props) {
  const { t } = useLocale();
  return (
    <div className="flex gap-2 pl-10">
      <button
        type="button"
        onClick={onConfirm}
        disabled={disabled}
        aria-label={t("Confirm")}
        className="flex h-11 flex-1 items-center justify-center gap-1.5 rounded-[10px] bg-bronze px-4 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep disabled:cursor-not-allowed disabled:bg-line disabled:text-ink-soft"
      >
        <Check size={16} aria-hidden="true" />
        {t("Confirm")}</button>
      <button
        type="button"
        onClick={onCancel}
        disabled={disabled}
        aria-label={t("Cancel")}
        className="flex h-11 flex-1 items-center justify-center rounded-[10px] border border-bronze px-4 text-sm font-semibold text-bronze-deep transition-colors hover:bg-bronze-soft disabled:cursor-not-allowed disabled:border-line disabled:text-ink-soft disabled:hover:bg-transparent"
      >
        {t("Cancel")}</button>
    </div>
  );
}
