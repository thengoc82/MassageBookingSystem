"use client";
import { useLocale } from "@/contexts/LocaleContext";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { format } from "date-fns";
import type { Message } from "@/lib/hooks/useChat";

type Props = {
  message: Message;
};

function Citation({ url, number }: { url: string; number: number }) {
  const { t } = useLocale();
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="ml-1 inline-block h-5 w-5 rounded-full bg-bronze-soft text-center text-xs font-semibold leading-5 text-bronze-deep ring-1 ring-line transition hover:bg-line"
      title={t('Source: {url}', { url })}
    >
      {number}
    </a>
  );
}

/**
 * ChatMessage
 *
 * Renders a user or assistant message bubble with timestamp, content,
 * and citations. User messages are right-aligned bronze; assistant
 * messages are left-aligned white.
 */
export default function ChatMessage({ message }: Props) {
  const { locale, t } = useLocale();
  const isUser = message.role === "user";
  const alignment = isUser ? "items-end" : "items-start";
  const bubbleColor = isUser
    ? "bg-bronze text-white"
    : "bg-white text-espresso ring-1 ring-line";

  return (
    <div className={`flex flex-col ${alignment}`}>
      <div
        className={`flex max-w-[88%] flex-col rounded-2xl px-3.5 py-2.5 text-[0.9375rem] leading-relaxed ${bubbleColor} ${
          isUser ? "rounded-br-sm" : "rounded-bl-sm"
        }`}
      >
        <div className="prose prose-sm max-w-none text-inherit prose-p:my-1 prose-headings:my-2 prose-a:text-inherit prose-a:underline">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              table: ({ children }) => (
                <div className="my-2 max-w-full overflow-x-auto rounded-lg border border-line">
                  <table className="min-w-full border-collapse text-left text-sm">{children}</table>
                </div>
              ),
              th: ({ children }) => <th className="whitespace-nowrap border-b border-line bg-cream px-2 py-1.5 font-semibold">{children}</th>,
              td: ({ children }) => <td className="border-b border-line px-2 py-1.5 align-top last:whitespace-nowrap">{children}</td>,
            }}
          >
            {message.content}
          </ReactMarkdown>
        </div>

        {message.citations && message.citations.length > 0 && (
          <div className="mt-2 border-t border-line pt-2">
            <span className="text-xs font-semibold text-ink-soft">
              {t("Sources:")}</span>
            {message.citations.map((c, i) => (
              <Citation key={c.url} url={c.url} number={i + 1} />
            ))}
          </div>
        )}
      </div>

      <time
        dateTime={message.timestamp}
        className="mt-1 text-xs text-ink-soft"
      >
        {format(new Date(message.timestamp), locale === 'vi' ? 'HH:mm' : 'h:mm a')}
      </time>
    </div>
  );
}
