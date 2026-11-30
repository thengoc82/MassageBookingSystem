import { act, render, renderHook, screen, fireEvent, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import LanguageSelector from "@/components/LanguageSelector";
import { LocaleProvider, useLocale } from "./LocaleContext";
import { useChat } from "@/lib/hooks/useChat";

jest.mock("uuid", () => ({ v4: () => "test-session" }));

function FormProbe() {
  const { t } = useLocale();
  return <><LanguageSelector /><label>{t("Phone Number")}<input aria-label="booking phone" /></label></>;
}

beforeEach(() => localStorage.clear());

test("Vietnamese is the default, selection is immediate and persists without clearing an input", async () => {
  const view = render(<LocaleProvider><FormProbe /></LocaleProvider>);
  expect(screen.getByText("Số điện thoại")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("booking phone"), { target: { value: "0901234567" } });
  fireEvent.change(screen.getByLabelText("Ngôn ngữ"), { target: { value: "en" } });
  expect(screen.getByText("Phone Number")).toBeInTheDocument();
  expect(screen.getByLabelText("booking phone")).toHaveValue("0901234567");
  expect(localStorage.getItem("massage-booking-language")).toBe("en");
  view.unmount();
  render(<LocaleProvider><FormProbe /></LocaleProvider>);
  await waitFor(() => expect(screen.getByText("Phone Number")).toBeInTheDocument());
});

test("switching locale keeps the chat session and history", async () => {
  const fetchMock = jest.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ success: true, session_id: "same", message: "Hello", phase: "greeting" }),
  });
  const previousFetch = global.fetch;
  global.fetch = fetchMock as typeof fetch;
  try {
    const wrapper = ({ children }: { children: ReactNode }) => <LocaleProvider>{children}</LocaleProvider>;
    const { result } = renderHook(() => ({ chat: useChat(null), locale: useLocale() }), { wrapper });
    await act(async () => { await result.current.chat.sendMessage("Xin chào"); });
    act(() => result.current.locale.setLocale("en"));
    expect(result.current.chat.messages).toHaveLength(2);
    await act(async () => { await result.current.chat.sendMessage("hello"); });
    const first = JSON.parse(fetchMock.mock.calls[0][1].body);
    const second = JSON.parse(fetchMock.mock.calls[1][1].body);
    expect(first.session_id).toBe(second.session_id);
    expect(first.locale).toBe("vi");
    expect(second.locale).toBe("en");
    expect(result.current.chat.messages).toHaveLength(4);
  } finally {
    global.fetch = previousFetch;
  }
});
