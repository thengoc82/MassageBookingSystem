import { act, renderHook } from "@testing-library/react";
import { useChat } from "./useChat";

jest.mock("uuid", () => ({ v4: () => "test-id" }));

it("shows only an active draft and clears it after confirmation and later questions", async () => {
  const fetchMock = jest.fn()
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        success: true, session_id: "s1", message: "Please confirm",
        phase: "confirming_action",
        booking_progress: {
          active: true, stage: "confirmation", details: { people: 2 },
          missing: [], requires_confirmation: true,
        },
      }),
    })
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        success: true, session_id: "s1", message: "Booked",
        phase: "booking_complete",
        booking_progress: {
          active: false, stage: null, details: {},
          missing: [], requires_confirmation: false,
        },
      }),
    })
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        success: true, session_id: "s1", message: "Here are our services",
        phase: "booking_complete",
      }),
    });
  const originalFetch = global.fetch;
  global.fetch = fetchMock as typeof fetch;
  try {
    const { result } = renderHook(() => useChat(null));
    await act(async () => { await result.current.sendMessage("Book a massage"); });
    expect(result.current.pendingConfirmation).toBe(true);
    expect(result.current.bookingProgress?.details.people).toBe(2);
    await act(async () => { await result.current.sendMessage("yes", true); });
    expect(result.current.pendingConfirmation).toBe(false);
    expect(result.current.bookingProgress).toBeNull();
    await act(async () => { await result.current.sendMessage("What services do you offer?"); });
    expect(result.current.bookingProgress).toBeNull();
  } finally {
    global.fetch = originalFetch;
  }
});

it("hides confirmation when its network result is unknown", async () => {
  const fetchMock = jest.fn()
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        success: true, session_id: "s1", message: "Please confirm",
        phase: "confirming_action",
        booking_progress: {
          active: true, stage: "confirmation", details: {},
          missing: [], requires_confirmation: true,
        },
      }),
    })
    .mockRejectedValueOnce(new Error("Network disconnected"));
  const originalFetch = global.fetch;
  global.fetch = fetchMock as typeof fetch;
  try {
    const { result } = renderHook(() => useChat(null));
    await act(async () => { await result.current.sendMessage("Book a massage"); });
    expect(result.current.pendingConfirmation).toBe(true);
    await act(async () => { await result.current.sendMessage("yes", true); });
    expect(result.current.pendingConfirmation).toBe(false);
    expect(result.current.bookingProgress).toBeNull();
    expect(result.current.error).toContain("couldn't verify");
  } finally {
    global.fetch = originalFetch;
  }
});

it("reuses the tab session after the chat hook remounts", async () => {
  window.sessionStorage.clear();
  const fetchMock = jest.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ success: true, session_id: "test-id", message: "Hello" }),
  });
  const originalFetch = global.fetch;
  global.fetch = fetchMock as typeof fetch;
  try {
    const first = renderHook(() => useChat(null));
    await act(async () => { await first.result.current.sendMessage("hello"); });
    first.unmount();
    const second = renderHook(() => useChat(null));
    await act(async () => { await second.result.current.sendMessage("hello again"); });
    const firstBody = JSON.parse(fetchMock.mock.calls[0][1].body);
    const secondBody = JSON.parse(fetchMock.mock.calls[1][1].body);
    expect(secondBody.session_id).toBe(firstBody.session_id);
    expect(window.sessionStorage.getItem("chatbot.session.v1:guest")).toBe(firstBody.session_id);
    second.unmount();
  } finally {
    global.fetch = originalFetch;
    window.sessionStorage.clear();
  }
});

it("offers the server's nearest free slots and books the chosen one", async () => {
  const fetchMock = jest.fn()
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        success: true, session_id: "s1", message: "10:00 is unavailable.",
        phase: "searching_slots",
        data: { suggestions: [
          { date: "2026-12-05", startTime: "14:30", endTime: "15:30", therapists: ["Tanaka Yuki"] },
        ] },
      }),
    })
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({ success: true, session_id: "s1", message: "Confirm?", phase: "searching_slots" }),
    });
  const originalFetch = global.fetch;
  global.fetch = fetchMock as typeof fetch;
  try {
    const { result } = renderHook(() => useChat(null));
    await act(async () => { await result.current.sendMessage("Book at 10:00"); });
    expect(result.current.suggestions).toHaveLength(1);

    await act(async () => { result.current.chooseSuggestion(result.current.suggestions[0]); });
    expect(JSON.parse(fetchMock.mock.calls[1][1].body).message).toBe("Book 14:30 on 2026-12-05");
    expect(result.current.suggestions).toEqual([]);
  } finally {
    global.fetch = originalFetch;
  }
});
