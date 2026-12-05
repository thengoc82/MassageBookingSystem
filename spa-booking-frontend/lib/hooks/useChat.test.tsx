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

it("keeps package branch choices and session ID after a network failure, then retries", async () => {
  window.sessionStorage.clear();
  const pkg = { type: "package" as const, packageId: 1, label: "Gói 30 ngày" };
  const branch = { type: "branch" as const, branchId: 1, label: "An Nhiên - Bến Thành" };
  const treatment = { type: "treatment" as const, courseId: 10, label: "Massage toàn thân" };
  const fetchMock = jest.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({
      success: true, session_id: "test-id", message: "Choose a package", choices: [pkg],
    }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({
      success: true, session_id: "test-id", message: "Choose a branch", choices: [branch],
    }) })
    .mockRejectedValueOnce(new TypeError("NetworkError when attempting to fetch resource."))
    .mockResolvedValueOnce({ ok: true, json: async () => ({
      success: true, session_id: "test-id", message: "Choose a treatment", choices: [treatment],
    }) });
  const originalFetch = global.fetch;
  global.fetch = fetchMock as typeof fetch;
  try {
    const { result } = renderHook(() => useChat(null));
    await act(async () => { await result.current.sendMessage("mua gói"); });
    await act(async () => { await result.current.sendChoice(result.current.choices[0]); });
    expect(result.current.choices).toEqual([branch]);
    await act(async () => { await result.current.sendChoice(branch); });
    expect(result.current.error).toContain("NetworkError");
    expect(result.current.choices).toEqual([branch]);
    await act(async () => { await result.current.sendChoice(result.current.choices[0]); });
    expect(result.current.choices).toEqual([treatment]);
    const bodies = fetchMock.mock.calls.map((call) => JSON.parse(call[1].body));
    expect(bodies.map((body) => body.session_id)).toEqual(["test-id", "test-id", "test-id", "test-id"]);
    expect(bodies[1].choice).toEqual({ type: "package", packageId: 1 });
    expect(bodies[2].choice).toEqual({ type: "branch", branchId: 1 });
    expect(bodies[3].choice).toEqual(bodies[2].choice);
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
    expect(JSON.parse(fetchMock.mock.calls[1][1].body).choice).toEqual({ type: "time", date: "2026-12-05", startTime: "14:30" });
    expect(result.current.suggestions).toEqual([]);
  } finally {
    global.fetch = originalFetch;
  }
});

it("sends a typed service choice and keeps later text replies working", async () => {
  const choice = { type: "service" as const, courseId: 7, duration: 60, label: "60 min · 500,000đ", courseName: "Massage" };
  const fetchMock = jest.fn().mockResolvedValueOnce({ ok: true, json: async () => ({
    success: true, session_id: "s1", message: "Choose a service", choices: [choice],
  }) }).mockResolvedValueOnce({ ok: true, json: async () => ({
    success: true, session_id: "s1", message: "What date?", choices: [],
  }) }).mockResolvedValueOnce({ ok: true, json: async () => ({
    success: true, session_id: "s1", message: "What time?",
  }) });
  const originalFetch = global.fetch;
  global.fetch = fetchMock as typeof fetch;
  try {
    const { result } = renderHook(() => useChat(null));
    await act(async () => { await result.current.sendMessage("Book a massage"); });
    await act(async () => { await result.current.sendChoice(result.current.choices[0]); });
    expect(JSON.parse(fetchMock.mock.calls[1][1].body).choice).toEqual({ type: "service", courseId: 7, duration: 60 });
    await act(async () => { await result.current.sendMessage("2026-12-10"); });
    expect(JSON.parse(fetchMock.mock.calls[2][1].body).message).toBe("2026-12-10");
  } finally { global.fetch = originalFetch; }
});

it("uses server progress and choices after add-on clicks and text removal", async () => {
  const addon = { type: "addon" as const, courseId: 8, courseName: "Massage tinh dầu",
    duration: 15, price: 100000, action: "add" as const, label: "15 min · 100,000đ" };
  const selected = { ...addon, action: "remove" as const, selected: true };
  const progress = (duration: number, price: number, add_ons?: string) => ({
    active: true, stage: "details", details: { service: "Massage", duration, total_price: price, add_ons },
    missing: ["date"], requires_confirmation: false,
  });
  const fetchMock = jest.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ success: true, session_id: "s1", message: "Choose add-ons",
      choices: [addon], booking_progress: progress(60, 500000) }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ success: true, session_id: "s1", message: "What date?",
      choices: [selected], booking_progress: progress(75, 600000, "Massage tinh dầu") }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ success: true, session_id: "s1", message: "What date?",
      choices: [addon], booking_progress: progress(60, 500000) }) });
  const originalFetch = global.fetch;
  global.fetch = fetchMock as typeof fetch;
  try {
    const { result } = renderHook(() => useChat(null));
    await act(async () => { await result.current.sendMessage("Book"); });
    await act(async () => { await result.current.sendChoice(result.current.choices[0]); });
    expect(JSON.parse(fetchMock.mock.calls[1][1].body).choice).toEqual({
      type: "addon", courseId: 8, duration: 15, price: 100000, action: "add",
    });
    expect(result.current.bookingProgress?.details).toMatchObject({ duration: 75, total_price: 600000,
      add_ons: "Massage tinh dầu" });
    expect(result.current.choices[0]).toMatchObject({ selected: true, action: "remove" });
    await act(async () => { await result.current.sendMessage("Bỏ dịch vụ bổ sung"); });
    expect(result.current.bookingProgress?.details).toMatchObject({ duration: 60, total_price: 500000 });
    expect(result.current.choices[0]).toMatchObject({ action: "add" });
  } finally { global.fetch = originalFetch; }
});

it("submits a staff preference through the same chat endpoint", async () => {
  const staff = { type: "staff" as const, preferenceType: "specific" as const,
    preferenceValue: 1, label: "Aiko Tanaka" };
  const fetchMock = jest.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({
      success: true, session_id: "s1", message: "Choose a staff member", choices: [staff],
    }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({
      success: true, session_id: "s1", message: "What phone number?", choices: [],
      booking_progress: { active: true, stage: "contact", details: { therapist: "Aiko Tanaka" },
        missing: ["phone"], requires_confirmation: false },
    }) });
  const originalFetch = global.fetch;
  global.fetch = fetchMock as typeof fetch;
  try {
    const { result } = renderHook(() => useChat(null));
    await act(async () => { await result.current.sendMessage("Book a massage"); });
    await act(async () => { await result.current.sendChoice(result.current.choices[0]); });
    expect(JSON.parse(fetchMock.mock.calls[1][1].body).choice).toEqual({
      type: "staff", preferenceType: "specific", preferenceValue: 1,
    });
    expect(result.current.bookingProgress?.details.therapist).toBe("Aiko Tanaka");
  } finally { global.fetch = originalFetch; }
});

it("keeps choices visible but blocks duplicate clicks while a reply is pending", async () => {
  const branch = { type: "branch" as const, branchId: 12, label: "Quận 1" };
  let finish!: (response: { ok: boolean; json: () => Promise<unknown> }) => void;
  const pending = new Promise<{ ok: boolean; json: () => Promise<unknown> }>((resolve) => { finish = resolve; });
  const fetchMock = jest.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ success: true, session_id: "s", message: "Choose a branch", choices: [branch] }) })
    .mockReturnValueOnce(pending);
  const originalFetch = global.fetch;
  global.fetch = fetchMock as typeof fetch;
  try {
    const { result } = renderHook(() => useChat(null));
    await act(async () => { await result.current.sendMessage("Book a massage"); });
    act(() => {
      void result.current.sendChoice(result.current.choices[0]);
      void result.current.sendChoice(result.current.choices[0]);
    });
    expect(result.current.isLoading).toBe(true);
    expect(result.current.choices).toEqual([branch]);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    await act(async () => { finish({ ok: true, json: async () => ({ success: true, session_id: "s", message: "Choose a service", choices: [] }) }); });
    expect(result.current.isLoading).toBe(false);
  } finally { global.fetch = originalFetch; }
});
