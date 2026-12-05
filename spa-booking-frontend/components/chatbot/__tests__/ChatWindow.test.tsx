import React from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ChatWindow from "../ChatWindow";
import { useChat } from "@/lib/hooks/useChat";
import { LocaleProvider } from "@/contexts/LocaleContext";

// Mock the dependencies
jest.mock("@/lib/hooks/useChat", () => ({
  useChat: jest.fn(),
}));

jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ user: { id: "user-123" } }),
}));

jest.mock("date-fns", () => ({
  format: () => "12:00 PM",
}));

const mockUseChat = useChat as jest.Mock;

describe("ChatWindow", () => {
  const mockSendMessage = jest.fn();
  const mockSetInput = jest.fn();

  it("shows package add-ons and sends their selection controls", async () => {
    const sendChoice = jest.fn();
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput, sendMessage: mockSendMessage,
      sendChoice, choices: [
        { type: "addon", courseId: 21, courseName: "Đá nóng", duration: 15, price: 80000, action: "add", label: "15 min · 80.000đ" },
        { type: "addon", courseId: 22, courseName: "Ngâm chân", duration: 10, price: 50000, action: "add", label: "10 min · 50.000đ" },
        { type: "addon_continue", label: "Không chọn thêm" },
      ],
      isLoading: false, error: null, pendingConfirmation: false, confirm: jest.fn(), cancel: jest.fn(),
    });
    render(<ChatWindow onClose={() => {}} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Add Đá nóng/ }));
    await user.click(screen.getByRole("button", { name: /Add Ngâm chân/ }));
    await user.click(screen.getByRole("button", { name: "Không chọn thêm" }));
    expect(sendChoice.mock.calls.map(([choice]) => choice.type)).toEqual(["addon", "addon", "addon_continue"]);
  });

  it("opens the package date picker and disables an invalid weekday", async () => {
    const sendChoice = jest.fn();
    const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
    const weekday = (new Date(`${today}T12:00:00Z`).getUTCDay() + 6) % 7;
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput, sendMessage: mockSendMessage,
      sendChoice, choices: [
        { type: "date", date: today, label: "Hôm nay", disabled: true },
        { type: "date_picker", label: "Chọn ngày khác", minDate: today, allowedWeekday: weekday },
      ],
      isLoading: false, error: null, pendingConfirmation: false, confirm: jest.fn(), cancel: jest.fn(),
    });
    render(<ChatWindow onClose={() => {}} />);
    const user = userEvent.setup();
    expect(screen.getByRole("button", { name: "Hôm nay" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Chọn ngày khác" }));
    const input = screen.getByLabelText("Ngày bắt đầu");
    const tomorrow = new Date(`${today}T12:00:00Z`);
    tomorrow.setUTCDate(tomorrow.getUTCDate() + 1);
    fireEvent.change(input, { target: { value: tomorrow.toISOString().slice(0, 10) } });
    expect(screen.getByRole("button", { name: "Chọn ngày" })).toBeDisabled();
    const valid = new Date(`${today}T12:00:00Z`);
    valid.setUTCDate(valid.getUTCDate() + 7);
    fireEvent.change(input, { target: { value: valid.toISOString().slice(0, 10) } });
    await user.click(screen.getByRole("button", { name: "Chọn ngày" }));
    expect(sendChoice).toHaveBeenCalledWith(expect.objectContaining({ type: "date", date: valid.toISOString().slice(0, 10) }));
  });

  beforeEach(() => {
    mockUseChat.mockReturnValue({
      messages: [],
      input: "",
      setInput: mockSetInput,
      sendMessage: mockSendMessage,
      isLoading: false,
      error: null,
      pendingConfirmation: false,
      confirm: jest.fn(),
      cancel: jest.fn(),
    });
    jest.clearAllMocks();
  });

  it("renders correctly", () => {
    render(<ChatWindow onClose={() => {}} />);

    expect(screen.getByText("Booking Assistant")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Type a message…")).toBeInTheDocument();
  });

  it("calls sendMessage when the send button is clicked", async () => {
    const user = userEvent.setup();
    mockUseChat.mockReturnValueOnce({
      ...mockUseChat(),
      input: "Hello",
    });

    render(<ChatWindow onClose={() => {}} />);

    const input = screen.getByPlaceholderText("Type a message…");
    await user.type(input, "Hello");
    const sendButton = screen.getByText("Send");
    await user.click(sendButton);

    expect(mockSendMessage).toHaveBeenCalledWith("Hello");
  });

  it("disables input and button when loading", () => {
    mockUseChat.mockReturnValueOnce({
      ...mockUseChat(),
      isLoading: true,
    });

    render(<ChatWindow onClose={() => {}} />);

    expect(screen.getByPlaceholderText("Waiting for response…")).toBeDisabled();
    expect(screen.getByText("Send")).toBeDisabled();
  });

  it("shows an error message", () => {
    mockUseChat.mockReturnValueOnce({
      ...mockUseChat(),
      error: "Something went wrong",
    });

    render(<ChatWindow onClose={() => {}} />);

    expect(screen.getByText("Something went wrong")).toBeInTheDocument();
  });

  it("renders only server-reported booking details and confirmation", () => {
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput,
      sendMessage: mockSendMessage, isLoading: false, error: null,
      pendingConfirmation: true, confirm: jest.fn(), cancel: jest.fn(),
      bookingProgress: {
        active: true, stage: "confirmation",
        details: { shop: "Shinjuku Store", date: "2026-12-10", time: "17:00", duration: 15,
          people: 2, phone: "0901234567", total_price: 800000,
          booking_code: "BK202612100001", status: "Booked" },
        missing: [], requires_confirmation: true,
      },
    });
    render(<ChatWindow onClose={() => {}} />);
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Shinjuku Store");
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("people2");
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("15 min");
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("10/12/2026");
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("800,000");
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("BK202612100001");
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Booked");
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("••••4567");
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Checked time17:00");
    expect(screen.getByRole("button", { name: "Confirm" })).toBeInTheDocument();
  });

  it("does not render a completed booking as current progress", () => {
    mockUseChat.mockReturnValue({
      messages: [{ id: "confirmation", role: "assistant", content: "Confirmed BK202612100001", timestamp: "2026-12-02T00:00:00Z" }],
      input: "", setInput: mockSetInput, sendMessage: mockSendMessage,
      isLoading: false, error: null, pendingConfirmation: false,
      confirm: jest.fn(), cancel: jest.fn(),
      bookingProgress: { active: true, stage: "complete",
        details: { booking_code: "BK202612100001" }, missing: [], requires_confirmation: false },
    });
    render(<ChatWindow onClose={() => {}} />);
    expect(screen.getByText(/Confirmed BK202612100001/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Booking progress")).not.toBeInTheDocument();
  });

  it("marks the current step and sends reselect actions through chat", async () => {
    const sendMessage = jest.fn();
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput, sendMessage,
      isLoading: false, error: null, pendingConfirmation: false,
      confirm: jest.fn(), cancel: jest.fn(),
      bookingProgress: { active: true, stage: "details",
        details: { shop: "An Nhiên - Bến Thành", service: "Massage chân", duration: 30 },
        missing: ["date", "people", "time", "phone"], requires_confirmation: false },
    });
    render(<ChatWindow onClose={() => {}} />);
    const progress = screen.getByLabelText("Booking progress");
    expect(progress).toHaveTextContent("Massage chân");
    expect(progress).toHaveTextContent("Next: Choose a date");
    expect(progress).not.toHaveTextContent("An Nhiên - Bến Thành");
    await userEvent.click(screen.getByRole("button", { name: "Show details" }));
    expect(progress).toHaveTextContent("An Nhiên - Bến Thành");
    expect(progress).toHaveTextContent("Next:");
    expect(progress.querySelector('[aria-current="step"]')).toHaveTextContent("details");
    await userEvent.click(screen.getByRole("button", { name: "Change branch" }));
    await userEvent.click(screen.getByRole("button", { name: "Change service" }));
    expect(sendMessage).toHaveBeenNthCalledWith(1, "change branch");
    expect(sendMessage).toHaveBeenNthCalledWith(2, "change service");
  });

  it("keeps the booking summary short by default and collapses it at the next step", async () => {
    const progress = (stage: string) => ({ active: true, stage,
      details: { shop: "Quận 1 Spa", service: "Massage toàn thân", add_ons: "Massage tinh dầu", duration: 75 },
      missing: stage === "details" ? ["date"] : ["time"], requires_confirmation: false });
    const chat = (stage: string) => ({ ...mockUseChat(), bookingProgress: progress(stage) });
    mockUseChat.mockReturnValue(chat("details"));
    const { rerender } = render(<ChatWindow onClose={() => {}} />);
    const summary = screen.getByLabelText("Booking progress");
    expect(summary).toHaveTextContent("Next: Choose a date");
    expect(summary).toHaveTextContent("Massage toàn thân · +1 add-on · 75 min");
    expect(screen.queryByLabelText("Booking steps")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change service" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show details" }));
    expect(summary).toHaveTextContent("Massage tinh dầu");
    expect(screen.getByRole("button", { name: "Change service" })).toBeInTheDocument();
    mockUseChat.mockReturnValue(chat("time"));
    rerender(<ChatWindow onClose={() => {}} />);
    expect(summary).toHaveTextContent("Next: Choose a time");
    expect(screen.queryByLabelText("Booking steps")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show details" })).toHaveAttribute("aria-expanded", "false");
  });

  it("scrolls the active control into view, then shows the full final review", () => {
    const scrollIntoView = jest.fn();
    HTMLElement.prototype.scrollIntoView = scrollIntoView;
    const progress = (stage: string) => ({ active: true, stage,
      details: { shop: "Quận 1 Spa", service: "Massage toàn thân", duration: 60 },
      missing: stage === "details" ? ["date"] : [], requires_confirmation: stage === "confirmation" });
    const chat = (stage: string, choices: object[] = []) => ({ ...mockUseChat(),
      bookingProgress: progress(stage), choices });
    mockUseChat.mockReturnValue(chat("details"));
    const { rerender } = render(<ChatWindow onClose={() => {}} />);
    expect(scrollIntoView.mock.instances.at(-1)).toBe(screen.getByLabelText("Booking date"));
    mockUseChat.mockReturnValue(chat("time", [{ type: "time", date: "2099-01-02", startTime: "17:00", label: "17:00" }]));
    rerender(<ChatWindow onClose={() => {}} />);
    expect(scrollIntoView.mock.instances.at(-1)).toBe(screen.getByLabelText("Booking choices"));
    mockUseChat.mockReturnValue(chat("confirmation"));
    rerender(<ChatWindow onClose={() => {}} />);
    expect(scrollIntoView.mock.instances.at(-1)).toBe(screen.getByLabelText("Booking progress"));
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Quận 1 Spa");
    expect(screen.queryByRole("button", { name: "Show details" })).not.toBeInTheDocument();
  });

  it.each(["details", "time", "therapist", "contact", "confirmation"])(
    "hides stale service catalog choices during %s while retaining the booking summary", async (stage) => {
      mockUseChat.mockReturnValue({
        messages: [], input: "", setInput: mockSetInput, sendMessage: mockSendMessage,
        isLoading: false, error: null, pendingConfirmation: false,
        confirm: jest.fn(), cancel: jest.fn(), sendChoice: jest.fn(),
        bookingProgress: { active: true, stage, details: {
          shop: "Quận 1 Spa", service: "Massage toàn thân", add_ons: "Massage tinh dầu", duration: 75,
        }, missing: stage === "details" ? ["date"] : [], requires_confirmation: false },
        choices: [
          { type: "service", courseId: 7, courseName: "Massage toàn thân", duration: 60, price: 500000,
            label: "60 min · 500,000đ" },
          { type: "addon", courseId: 8, courseName: "Massage tinh dầu", duration: 15, price: 100000,
            action: "remove", label: "15 min · 100,000đ" },
          { type: "service_confirmation", label: "Confirm services" },
        ],
      });
      render(<ChatWindow onClose={() => {}} />);
      expect(screen.queryByRole("region", { name: "Primary service" })).not.toBeInTheDocument();
      expect(screen.queryByRole("region", { name: "Additional services (Add-ons)" })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Confirm services" })).not.toBeInTheDocument();
      expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Massage toàn thân");
      if (stage !== "confirmation") {
        expect(screen.getByLabelText("Booking progress")).toHaveTextContent("+1 add-on");
        await userEvent.click(screen.getByRole("button", { name: "Show details" }));
      }
      expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Massage tinh dầu");
      if (stage === "details") expect(screen.getByLabelText("Booking date")).toBeInTheDocument();
    },
  );

  it("reopens service choices when the saved step returns to service, then closes them again", async () => {
    const serviceChoices = [
      { type: "service", courseId: 7, courseName: "Massage toàn thân", duration: 60, price: 500000,
        label: "60 min · 500,000đ", selected: true },
      { type: "addon", courseId: 8, courseName: "Massage tinh dầu", duration: 15, price: 100000,
        action: "remove", label: "15 min · 100,000đ", selected: true },
      { type: "service_confirmation", label: "Confirm services" },
    ];
    const progress = (stage: string) => ({ active: true, stage,
      details: { service: "Massage toàn thân", add_ons: "Massage tinh dầu", duration: 75 },
      missing: ["date"], requires_confirmation: false });
    const chat = (stage: string) => ({ messages: [], input: "", setInput: mockSetInput,
      sendMessage: mockSendMessage, sendChoice: jest.fn(), isLoading: false, error: null,
      pendingConfirmation: false, confirm: jest.fn(), cancel: jest.fn(),
      bookingProgress: progress(stage), choices: serviceChoices });
    mockUseChat.mockReturnValue(chat("details"));
    const { rerender } = render(<ChatWindow onClose={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Show details" }));
    await userEvent.click(screen.getByRole("button", { name: "Change service" }));
    expect(mockSendMessage).toHaveBeenCalledWith("change service");
    mockUseChat.mockReturnValue(chat("service"));
    rerender(<ChatWindow onClose={() => {}} />);
    expect(screen.getByRole("region", { name: "Primary service" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Additional services (Add-ons)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirm services" })).toBeInTheDocument();
    mockUseChat.mockReturnValue(chat("details"));
    rerender(<ChatWindow onClose={() => {}} />);
    expect(screen.queryByRole("region", { name: "Primary service" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show details" }));
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Massage tinh dầu");
  });

  it("lets a customer select an open booking date through the chat path", async () => {
    const sendMessage = jest.fn();
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput, sendMessage,
      isLoading: false, error: null, pendingConfirmation: false,
      confirm: jest.fn(), cancel: jest.fn(),
      bookingProgress: { active: true, stage: "details",
        details: { shop: "An Nhiên", service: "Massage chân", duration: 30 },
        missing: ["date", "people", "time", "phone"], requires_confirmation: false },
    });
    render(<ChatWindow onClose={() => {}} />);
    const date = screen.getByLabelText("Date") as HTMLInputElement;
    expect(date).toHaveAttribute("type", "date");
    expect(date.min).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    fireEvent.change(date, { target: { value: "2099-01-02" } });
    await userEvent.click(screen.getByRole("button", { name: "Choose date" }));
    expect(sendMessage).toHaveBeenCalledWith("2099-01-02");
  });

  it("uses the Vietnam calendar day for the date minimum", () => {
    jest.useFakeTimers().setSystemTime(new Date("2026-12-02T18:00:00Z"));
    try {
      mockUseChat.mockReturnValue({
        messages: [], input: "", setInput: mockSetInput, sendMessage: jest.fn(),
        isLoading: false, error: null, pendingConfirmation: false,
        confirm: jest.fn(), cancel: jest.fn(),
        bookingProgress: { active: true, stage: "details",
          details: { shop: "An Nhiên", service: "Massage chân", duration: 30 },
          missing: ["date"], requires_confirmation: false },
      });
      render(<ChatWindow onClose={() => {}} />);
      expect(screen.getByLabelText("Date")).toHaveAttribute("min", "2026-12-03");
    } finally {
      jest.useRealTimers();
    }
  });

  it("lets a customer change a saved date through the same chat path", async () => {
    const sendMessage = jest.fn();
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput, sendMessage,
      isLoading: false, error: null, pendingConfirmation: false,
      confirm: jest.fn(), cancel: jest.fn(),
      bookingProgress: { active: true, stage: "time",
        details: { shop: "An Nhiên", service: "Massage chân", duration: 30, date: "2099-01-02" },
        missing: ["time", "phone"], requires_confirmation: false },
    });
    render(<ChatWindow onClose={() => {}} />);
    expect(screen.queryByLabelText("Date")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show details" }));
    await userEvent.click(screen.getByRole("button", { name: "Change date" }));
    fireEvent.change(screen.getByLabelText("Date"), { target: { value: "2099-01-03" } });
    await userEvent.click(screen.getByRole("button", { name: "Choose date" }));
    expect(sendMessage).toHaveBeenCalledWith("change date to 2099-01-03");
  });

  it("shows suggested free times as quick replies", async () => {
    const user = userEvent.setup();
    const chooseSuggestion = jest.fn();
    const slot = { date: "2026-12-05", startTime: "14:30", endTime: "15:30", therapists: ["Tanaka Yuki"] };
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput,
      sendMessage: mockSendMessage, isLoading: false, error: null,
      pendingConfirmation: false, confirm: jest.fn(), cancel: jest.fn(),
      suggestions: [slot, slot], chooseSuggestion,
    });
    render(<ChatWindow onClose={() => {}} />);

    const nearest = within(screen.getByLabelText("Nearest free times"));
    expect(nearest.getAllByText("2026-12-05")).toHaveLength(1);
    const chip = nearest.getByRole("button", { name: /14:30/ });
    expect(chip).toHaveTextContent("Tanaka Yuki");
    await user.click(chip);
    expect(chooseSuggestion).toHaveBeenCalledWith(slot);
  });

  it("renders one time-only button for duplicate slot suggestions", () => {
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput,
      sendMessage: mockSendMessage, sendChoice: jest.fn(),
      isLoading: false, error: null, pendingConfirmation: false,
      bookingProgress: { active: true, stage: "time",
        details: { date: "2099-01-02" }, missing: ["time"], requires_confirmation: false },
      choices: [
        { type: "time", date: "2099-01-02", startTime: "17:00", label: "17:00" },
        { type: "time", date: "2099-01-02", startTime: "17:00", label: "2099-01-02 · 17:00" },
      ],
    });
    render(<ChatWindow onClose={() => {}} />);
    const times = within(screen.getByLabelText("Available times"));
    expect(times.getAllByRole("button", { name: "17:00" })).toHaveLength(1);
    expect(times.queryByRole("button", { name: /2099-01-02/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show details" }));
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Retained booking details");
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Choose a time to check availability.");
  });

  it("groups another day's time choices under one date and sends the chosen slot", async () => {
    const sendChoice = jest.fn();
    const first = { type: "time", date: "2099-01-03", startTime: "17:00", label: "2099-01-03 · 17:00" };
    const second = { type: "time", date: "2099-01-03", startTime: "17:15", label: "2099-01-03 · 17:15" };
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput, sendMessage: mockSendMessage,
      sendChoice, isLoading: false, error: null, pendingConfirmation: false,
      bookingProgress: { active: true, stage: "time", details: { date: "2099-01-02" },
        missing: ["time"], requires_confirmation: false },
      choices: [first, second],
    });
    render(<ChatWindow onClose={() => {}} />);
    const times = within(screen.getByLabelText("Available times"));
    expect(times.getAllByText("2099-01-03")).toHaveLength(1);
    expect(times.getByRole("button", { name: "17:00" })).toBeInTheDocument();
    await userEvent.click(times.getByRole("button", { name: "17:15" }));
    expect(sendChoice).toHaveBeenCalledWith(second);
  });

  it("renders branch details and submits its ID by keyboard", async () => {
    const sendChoice = jest.fn();
    const branch = { type: "branch", branchId: 12, label: "Quận 1", address: "12 Lê Lợi", openTime: "09:00", closeTime: "21:00" };
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput, sendMessage: mockSendMessage,
      isLoading: false, error: null, pendingConfirmation: false,
      choices: [branch], sendChoice, confirm: jest.fn(), cancel: jest.fn(),
    });
    render(<ChatWindow onClose={() => {}} />);
    const button = screen.getByRole("button", { name: /Quận 1/ });
    expect(button).not.toHaveTextContent("12 Lê Lợi");
    expect(button).toHaveTextContent("09:00–21:00");
    expect(button).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    expect(sendChoice).toHaveBeenCalledWith(branch);
  });

  it("renders translated staff choices and the selected staff in progress", async () => {
    const sendChoice = jest.fn();
    const specific = { type: "staff", preferenceType: "specific", preferenceValue: 1, label: "Aiko Tanaka" };
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput, sendMessage: mockSendMessage,
      isLoading: false, error: null, pendingConfirmation: false, sendChoice,
      choices: [{ type: "staff", preferenceType: "no_preference", label: "Any therapist" }, specific],
      bookingProgress: { active: true, stage: "therapist", details: {
        shop: "Quận 1 Spa", service: "Massage toàn thân", time: "12:00",
      }, missing: ["phone"], requires_confirmation: false },
    });
    render(<ChatWindow onClose={() => {}} />);
    expect(screen.getByRole("button", { name: "Any therapist" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Aiko Tanaka" }));
    expect(sendChoice).toHaveBeenCalledWith(specific);
    await userEvent.click(screen.getByRole("button", { name: "Show details" }));
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("12:00");
  });

  it("reopens staff selection from the saved booking details", async () => {
    const sendMessage = jest.fn();
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput, sendMessage,
      isLoading: false, error: null, pendingConfirmation: false,
      bookingProgress: { active: true, stage: "contact", details: {
        shop: "Quận 1 Spa", service: "Massage toàn thân", therapist: "Aiko Tanaka",
      }, missing: ["phone"], requires_confirmation: false },
    });
    render(<ChatWindow onClose={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Show details" }));
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Aiko Tanaka");
    await userEvent.click(screen.getByRole("button", { name: "Change staff" }));
    expect(sendMessage).toHaveBeenCalledWith("change therapist");
  });

  it("sends Vietnamese field changes when the interface is Vietnamese", async () => {
    const sendMessage = jest.fn();
    localStorage.setItem("massage-booking-language", "vi");
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput, sendMessage,
      isLoading: false, error: null, pendingConfirmation: false,
      bookingProgress: { active: true, stage: "confirmation", details: {
        shop: "Quận 1 Spa", service: "Massage toàn thân", therapist: "Aiko Tanaka",
      }, missing: [], requires_confirmation: true },
    });
    render(<LocaleProvider><ChatWindow onClose={() => {}} /></LocaleProvider>);
    await userEvent.click(screen.getByRole("button", { name: "Đổi nhân viên" }));
    expect(sendMessage).toHaveBeenCalledWith("đổi nhân viên");
    localStorage.removeItem("massage-booking-language");
  });

  it("shows service prices and disables choices while processing", () => {
    const choices = [
      { type: "service", courseId: 7, courseName: "Massage", description: "Relaxing massage", duration: 30, price: 300000, label: "30 min · 300,000đ" },
      { type: "service", courseId: 7, courseName: "Massage", description: "Relaxing massage", duration: 60, price: 500000, label: "60 min · 500,000đ" },
    ];
    mockUseChat.mockReturnValue({ messages: [], input: "", setInput: mockSetInput,
      sendMessage: mockSendMessage, sendChoice: jest.fn(), isLoading: true, error: null,
      pendingConfirmation: false, choices, confirm: jest.fn(), cancel: jest.fn(),
      bookingProgress: { active: true, stage: "service", details: {}, missing: ["service"], requires_confirmation: false } });
    render(<ChatWindow onClose={() => {}} />);
    expect(screen.getByText("Relaxing massage")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Massage, 30 min · 300,000đ" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Massage, 60 min · 500,000đ" })).toBeDisabled();
  });

  it("renders compact primary and add-on sections with selected and removable options", async () => {
    const sendChoice = jest.fn();
    const choices = [
      { type: "service", courseId: 7, courseName: "Massage toàn thân", duration: 60, price: 500000,
        label: "60 min · 500,000đ", selected: true, description: "Thư giãn toàn thân.",
        fullDescription: "Thư giãn toàn thân. Mô tả chi tiết về liệu trình." },
      { type: "service", courseId: 10, courseName: "Massage chân", duration: 30, price: 200000,
        label: "30 min · 200,000đ", selected: false },
      { type: "addon", courseId: 8, courseName: "Massage tinh dầu", duration: 15, price: 100000,
        label: "15 min · 100,000đ", selected: true, action: "remove" },
      { type: "addon", courseId: 9, courseName: "Chăm sóc đầu", duration: 20, price: 120000,
        label: "20 min · 120,000đ", selected: false, action: "add" },
      { type: "service_confirmation", label: "Confirm services" },
    ];
    mockUseChat.mockReturnValue({ messages: [], input: "", setInput: mockSetInput,
      sendMessage: mockSendMessage, sendChoice, isLoading: false, error: null,
      pendingConfirmation: false, choices, confirm: jest.fn(), cancel: jest.fn(),
      bookingProgress: { active: true, stage: "service", missing: ["date"], requires_confirmation: false,
        details: { service: "Massage toàn thân", add_ons: "Massage tinh dầu", duration: 75, total_price: 1200000 } },
    });
    render(<ChatWindow onClose={() => {}} />);
    const primary = screen.getByRole("region", { name: "Primary service" });
    const addons = screen.getByRole("region", { name: "Additional services (Add-ons)" });
    expect(within(primary).getAllByRole("button")).toHaveLength(2);
    expect(within(addons).getAllByRole("button")).toHaveLength(2);
    const selected = screen.getByRole("button", { name: "Remove Massage tinh dầu, 15 min · 100,000đ" });
    expect(selected).toHaveAttribute("aria-pressed", "true");
    expect(selected.className).toContain("min-h-9");
    expect(screen.getByText("Thư giãn toàn thân.")).toBeVisible();
    await userEvent.click(screen.getByText("Details"));
    expect(screen.getByText("Thư giãn toàn thân. Mô tả chi tiết về liệu trình.")).toBeVisible();
    expect(screen.queryByText("Thư giãn toàn thân.")).not.toBeInTheDocument();
    expect(primary.querySelector("details")?.className).toContain("leading-relaxed");
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("75 min");
    await userEvent.click(screen.getByRole("button", { name: "Show details" }));
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("1,200,000");
    expect(screen.getByLabelText("Booking progress").querySelector('[aria-current="step"]')).toHaveTextContent("service");
    await userEvent.click(screen.getByRole("button", { name: "Confirm services" }));
    expect(sendChoice).toHaveBeenCalledWith(choices[4]);
    await userEvent.click(selected);
    expect(sendChoice).toHaveBeenCalledWith(choices[2]);
    await userEvent.click(screen.getByRole("button", { name: "Add Chăm sóc đầu, 20 min · 120,000đ" }));
    expect(sendChoice).toHaveBeenCalledWith(choices[3]);
    expect(screen.getByLabelText("Booking choices").className).toContain("sm:p-2.5");
  });

  it("shows catalog add-ons before primary selection without allowing an early add", () => {
    mockUseChat.mockReturnValue({ messages: [], input: "", setInput: mockSetInput,
      sendMessage: mockSendMessage, sendChoice: jest.fn(), isLoading: false, error: null,
      pendingConfirmation: false, confirm: jest.fn(), cancel: jest.fn(),
      choices: [
        { type: "service", courseId: 7, courseName: "Massage", duration: 60, price: 500000,
          label: "60 min · 500,000đ" },
        { type: "addon", courseId: 8, courseName: "Massage tinh dầu", duration: 15,
          price: 100000, action: "add", disabled: true, label: "15 min · 100,000đ" },
      ],
      bookingProgress: { active: true, stage: "service", details: {}, missing: ["service"], requires_confirmation: false },
    });
    render(<ChatWindow onClose={() => {}} />);
    expect(screen.getByRole("region", { name: "Additional services (Add-ons)" })).toBeInTheDocument();
    expect(screen.getByText("Choose a primary service to add extras.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add Massage tinh dầu, 15 min · 100,000đ" })).toBeDisabled();
  });

  it("renders SePay bank-transfer payment card without simulated wording and links to payment page", () => {
    const syncPaymentStatus = jest.fn();
    mockUseChat.mockReturnValue({
      messages: [],
      input: "",
      setInput: mockSetInput,
      sendMessage: mockSendMessage,
      sendChoice: jest.fn(),
      isLoading: false,
      error: null,
      pendingConfirmation: false,
      confirm: jest.fn(),
      cancel: jest.fn(),
      pendingPayment: {
        bookingId: 42,
        bookingCode: "BK-2026-0042",
        status: "PENDING_PAYMENT",
        totalAmount: 650000,
        currency: "VND",
        invoiceUrl: "/bookings/42/pay",
        transactionRef: "SPBK2026004201ABCD",
      },
      syncPaymentStatus,
    });
    render(<ChatWindow onClose={() => {}} />);
    expect(screen.getByText("SePay bank transfer")).toBeInTheDocument();
    expect(screen.getByText(/BK-2026-0042/)).toBeInTheDocument();
    expect(screen.getByText("SPBK2026004201ABCD")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Proceed to Payment" })).toHaveAttribute("href", "/bookings/42/pay");
    expect(screen.queryByText(/SIMULATED PAYMENT/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Simulated/i)).not.toBeInTheDocument();
  });

  it("renders package and branch buttons and forwards the selected packageId/branchId", async () => {
    const sendChoice = jest.fn();
    const pkgChoices = [
      { type: "package" as const, packageId: 1, label: "Gói 30 ngày — 7.200.000đ", price: 7200000 },
      { type: "package" as const, packageId: 2, label: "Gói 90 ngày — 20.250.000đ", price: 20250000 },
    ];
    mockUseChat.mockReturnValue({
      messages: [],
      input: "",
      setInput: mockSetInput,
      sendMessage: mockSendMessage,
      sendChoice,
      isLoading: false,
      error: null,
      pendingConfirmation: false,
      confirm: jest.fn(),
      cancel: jest.fn(),
      choices: pkgChoices,
    });
    const { rerender } = render(<ChatWindow onClose={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Gói 30 ngày — 7.200.000đ" }));
    expect(sendChoice).toHaveBeenCalledWith(pkgChoices[0]);

    const branchChoices = [
      { type: "branch" as const, branchId: 1, label: "An Nhiên - Bến Thành" },
      { type: "branch" as const, branchId: 2, label: "An Nhiên - Thảo Điền" },
      { type: "branch" as const, branchId: 3, label: "An Nhiên - Phú Nhuận" },
    ];
    mockUseChat.mockReturnValue({
      messages: [],
      input: "",
      setInput: mockSetInput,
      sendMessage: mockSendMessage,
      sendChoice,
      isLoading: false,
      error: null,
      pendingConfirmation: false,
      confirm: jest.fn(),
      cancel: jest.fn(),
      choices: branchChoices,
    });
    rerender(<ChatWindow onClose={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "An Nhiên - Bến Thành" }));
    expect(sendChoice).toHaveBeenCalledWith(branchChoices[0]);
  });

  it("renders Pay now button for QR package purchase and omits it when pendingPayment is absent (cash)", () => {
    mockUseChat.mockReturnValue({
      messages: [],
      input: "",
      setInput: mockSetInput,
      sendMessage: mockSendMessage,
      sendChoice: jest.fn(),
      isLoading: false,
      error: null,
      pendingConfirmation: false,
      confirm: jest.fn(),
      cancel: jest.fn(),
      pendingPayment: {
        kind: "package",
        packageId: 99,
        bookingCode: "PK202612050001",
        status: "PENDING_PAYMENT",
        totalAmount: 7200000,
        currency: "VND",
        invoiceUrl: "/packages/99/pay",
        transactionRef: "PK202612050001",
      },
      syncPaymentStatus: jest.fn(),
    });
    const { rerender } = render(<ChatWindow onClose={() => {}} />);
    expect(screen.getByRole("link", { name: "Pay now" })).toHaveAttribute("href", "/packages/99/pay");
    expect(screen.getAllByText(/PK202612050001/).length).toBeGreaterThanOrEqual(1);

    mockUseChat.mockReturnValue({
      messages: [],
      input: "",
      setInput: mockSetInput,
      sendMessage: mockSendMessage,
      sendChoice: jest.fn(),
      isLoading: false,
      error: null,
      pendingConfirmation: false,
      confirm: jest.fn(),
      cancel: jest.fn(),
      pendingPayment: null,
    });
    rerender(<ChatWindow onClose={() => {}} />);
    expect(screen.queryByRole("link", { name: "Pay now" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Bank transfer payment")).not.toBeInTheDocument();
  });

  it("updates next action and unlocks add-ons once primary service and duration are selected", () => {
    mockUseChat.mockReturnValue({
      messages: [],
      input: "",
      setInput: mockSetInput,
      sendMessage: mockSendMessage,
      sendChoice: jest.fn(),
      isLoading: false,
      error: null,
      pendingConfirmation: false,
      confirm: jest.fn(),
      cancel: jest.fn(),
      bookingProgress: {
        active: true,
        stage: "service",
        details: { shop: "An Nhiên - Thảo Điền", service: "Massage toàn thân", people: 1 },
        missing: ["duration", "time", "phone"],
        requires_confirmation: false,
      },
      choices: [
        { type: "service", courseId: 7, courseName: "Massage toàn thân", duration: 30, price: 300000, label: "30 min · 300,000đ" },
        { type: "addon", courseId: 8, courseName: "Massage tinh dầu", duration: 15, price: 100000, label: "15 min · 100,000đ", action: "add", disabled: true },
      ],
    });
    const { rerender } = render(<ChatWindow onClose={() => {}} />);
    expect(screen.getByLabelText("Booking progress")).toHaveTextContent("Next: Choose a duration");
    expect(screen.getByRole("button", { name: "Add Massage tinh dầu, 15 min · 100,000đ" })).toBeDisabled();

    mockUseChat.mockReturnValue({
      messages: [],
      input: "",
      setInput: mockSetInput,
      sendMessage: mockSendMessage,
      sendChoice: jest.fn(),
      isLoading: false,
      error: null,
      pendingConfirmation: false,
      confirm: jest.fn(),
      cancel: jest.fn(),
      bookingProgress: {
        active: true,
        stage: "service",
        details: {
          shop: "An Nhiên - Thảo Điền",
          service: "Massage toàn thân",
          duration: 30,
          people: 1,
          price_per_guest: 300000,
          total_price: 300000,
        },
        missing: ["time", "phone"],
        requires_confirmation: false,
      },
      choices: [
        { type: "service", courseId: 7, courseName: "Massage toàn thân", duration: 30, price: 300000, label: "30 min · 300,000đ", selected: true },
        { type: "addon", courseId: 8, courseName: "Massage tinh dầu", duration: 15, price: 100000, label: "15 min · 100,000đ", action: "add", disabled: false },
        { type: "service_confirmation", label: "Confirm services" },
      ],
    });
    rerender(<ChatWindow onClose={() => {}} />);
    const progress = screen.getByLabelText("Booking progress");
    expect(progress).toHaveTextContent("Next: Confirm services");
    expect(progress).not.toHaveTextContent("Next: Choose services");
    expect(screen.getByRole("button", { name: "Add Massage tinh dầu, 15 min · 100,000đ" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Confirm services" })).toBeEnabled();
  });
});
