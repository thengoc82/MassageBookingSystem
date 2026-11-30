"use client";
import { useLocale } from "@/contexts/LocaleContext";

import { useState } from "react";
import ChatWindow from "./ChatWindow";
import { MessageCircle } from "lucide-react";

/**
 * ChatWidget
 *
 * Floating button + window. Mounts once in the root layout, persists
 * across page navigations within the SPA, and renders nothing if the
 * user has explicitly closed it for the session.
 */
export default function ChatWidget() {
  const { t } = useLocale();
  const [isOpen, setIsOpen] = useState(false);

  return (
    <div className="fixed bottom-4 right-4 z-50">
      <div hidden={!isOpen}>
        <ChatWindow onClose={() => setIsOpen(false)} />
      </div>
      {!isOpen && (
        <button
          type="button"
          onClick={() => setIsOpen(true)}
          aria-label={t("Open chat")}
          className="flex h-14 w-14 items-center justify-center rounded-full bg-celadon text-white shadow-lg transition-transform hover:scale-105 hover:bg-celadon-deep focus-visible:outline-2 focus-visible:outline-offset-2"
        >
          <MessageCircle size={24} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
