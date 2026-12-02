import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ChatWindow from "../ChatWindow";
import { useChat } from "@/lib/hooks/useChat";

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
        details: { shop: "Shinjuku Store", date: "2026-12-10", duration: 15,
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

  it("shows suggested free times as quick replies", async () => {
    const user = userEvent.setup();
    const chooseSuggestion = jest.fn();
    const slot = { date: "2026-12-05", startTime: "14:30", endTime: "15:30", therapists: ["Tanaka Yuki"] };
    mockUseChat.mockReturnValue({
      messages: [], input: "", setInput: mockSetInput,
      sendMessage: mockSendMessage, isLoading: false, error: null,
      pendingConfirmation: false, confirm: jest.fn(), cancel: jest.fn(),
      suggestions: [slot], chooseSuggestion,
    });
    render(<ChatWindow onClose={() => {}} />);

    const chip = screen.getByRole("button", { name: /14:30/ });
    expect(chip).toHaveTextContent("Tanaka Yuki");
    await user.click(chip);
    expect(chooseSuggestion).toHaveBeenCalledWith(slot);
  });
});
