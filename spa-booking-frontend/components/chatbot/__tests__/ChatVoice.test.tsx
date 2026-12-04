import React from "react";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ChatWindow from "../ChatWindow";
import { useChat } from "@/lib/hooks/useChat";
import { plainSpeech, SPEAK_KEY } from "@/lib/hooks/useVoice";

jest.mock("@/lib/hooks/useChat", () => ({ useChat: jest.fn() }));
jest.mock("@/contexts/AuthContext", () => ({ useAuth: () => ({ user: { id: "user-123" } }) }));
jest.mock("date-fns", () => ({ format: () => "12:00 PM" }));

const mockUseChat = useChat as jest.Mock;
const setInput = jest.fn();

function chat(messages: { id: string; role: "user" | "assistant"; content: string; timestamp: string }[] = []) {
  mockUseChat.mockReturnValue({
    messages, input: "", setInput, sendMessage: jest.fn(), isLoading: false, error: null,
    pendingConfirmation: false, confirm: jest.fn(), cancel: jest.fn(),
  });
}
const message = (id: string, content: string) => ({ id, role: "assistant" as const, content, timestamp: "2026-12-05T10:00:00Z" });

class FakeRecognition {
  static last: FakeRecognition | null = null;
  lang = ""; interimResults = false; continuous = false;
  onresult: ((event: { results: unknown[] }) => void) | null = null;
  onend: (() => void) | null = null; onerror: (() => void) | null = null;
  start = jest.fn(); stop = jest.fn(() => this.onend?.());
  constructor() { FakeRecognition.last = this; }
}

const speak = jest.fn();
const cancel = jest.fn();

beforeEach(() => {
  jest.clearAllMocks();
  window.localStorage.clear();
  Object.assign(window, {
    SpeechRecognition: FakeRecognition,
    SpeechSynthesisUtterance: function (this: { text: string }, text: string) { this.text = text; },
    speechSynthesis: { speak, cancel },
  });
});

afterEach(() => {
  delete (window as unknown as Record<string, unknown>).SpeechRecognition;
  delete (window as unknown as Record<string, unknown>).speechSynthesis;
});

test("dictation puts the spoken words into the message box", async () => {
  chat();
  render(<ChatWindow onClose={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: "Speak your message" }));
  expect(FakeRecognition.last?.start).toHaveBeenCalled();
  expect(FakeRecognition.last?.lang).toBe("en-US");
  act(() => FakeRecognition.last?.onresult?.({ results: [Object.assign([{ transcript: "book a massage" }], { isFinal: true })] }));
  expect(setInput).toHaveBeenCalledWith("book a massage");
  expect(screen.getByRole("button", { name: "Stop listening" })).toHaveAttribute("aria-pressed", "true");
});

test("replies are read aloud only after the user turns it on, and never the old history", async () => {
  chat([message("1", "Old reply")]);
  const view = render(<ChatWindow onClose={() => {}} />);
  chat([message("1", "Old reply"), message("2", "**Hello** there")]);
  view.rerender(<ChatWindow onClose={() => {}} />);
  expect(speak).not.toHaveBeenCalled(); // off by default

  await userEvent.click(screen.getByRole("button", { name: "Read replies aloud" }));
  expect(window.localStorage.getItem(SPEAK_KEY)).toBe("1");
  chat([message("1", "Old reply"), message("2", "**Hello** there"), message("3", "Pick a time")]);
  view.rerender(<ChatWindow onClose={() => {}} />);
  expect(speak).toHaveBeenCalledTimes(1);
  expect((speak.mock.calls[0][0] as { text: string }).text).toBe("Pick a time");
});

test("voice buttons are hidden where the browser has no speech support", () => {
  delete (window as unknown as Record<string, unknown>).SpeechRecognition;
  delete (window as unknown as Record<string, unknown>).speechSynthesis;
  chat();
  render(<ChatWindow onClose={() => {}} />);
  expect(screen.queryByRole("button", { name: "Speak your message" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Read replies aloud" })).toBeNull();
});

test("markdown is stripped before speaking", () => {
  expect(plainSpeech("**Total:** [see bill](http://x.y) | 500,000đ\n---\n# Done")).toBe("Total: see bill 500,000đ Done");
});
