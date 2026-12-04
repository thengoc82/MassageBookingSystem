import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import InvoicePaymentView from '../InvoicePaymentView';
import { api } from '@/lib/api';

jest.mock('@/lib/api', () => ({
  api: {
    bookings: {
      getPayment: jest.fn(),
      createPaymentAttempt: jest.fn(),
      simulatePayment: jest.fn(),
    },
  },
}));

function baseInvoice(overrides: Record<string, unknown> = {}) {
  const future = new Date(Date.now() + 9 * 60 * 1000).toISOString();
  return {
    simulated: true,
    disclaimer: 'SIMULATED PAYMENT - NOT A REAL TRANSACTION',
    booking: {
      bookingId: 42,
      bookingCode: 'BK202612040042',
      shopId: 1,
      shopName: 'Quận 1 Spa',
      phoneNumber: '0901234567',
      bookingDate: '2026-12-10',
      startTime: '15:00',
      endTime: '16:15',
      numberOfPeople: 1,
      status: 'PENDING_PAYMENT',
      totalAmount: 600000,
      currency: 'VND',
      therapistName: 'Therapist X',
      itemizedCourses: [
        { courseId: 1, courseName: 'Full Body Massage', courseType: 'main', duration: 60, unitPrice: 500000, guests: 1, subtotal: 500000 },
        { courseId: 2, courseName: 'Herbal Foot Soak', courseType: 'addon', duration: 15, unitPrice: 100000, guests: 1, subtotal: 100000 },
      ],
    },
    hold: {
      holdId: 10,
      holdUid: 'hold-uuid',
      bookingId: 42,
      shopId: 1,
      bookingDate: '2026-12-10',
      startAt: '2026-12-10T15:00:00',
      endAt: '2026-12-10T16:15:00',
      numberOfPeople: 1,
      status: 'ACTIVE',
      createdAt: new Date().toISOString(),
      expiresAt: future,
    },
    payment: {
      paymentId: 100,
      bookingId: 42,
      holdId: 10,
      transactionRef: 'SIM-BK202612040042-01-ABCD',
      amount: 600000,
      currency: 'VND',
      status: 'PENDING',
      attemptNumber: 1,
      qrPayload: '{"bookingCode":"BK202612040042","transactionRef":"SIM-BK202612040042-01-ABCD","amount":600000}',
      simulated: true,
      disclaimer: 'SIMULATED PAYMENT - NOT A REAL TRANSACTION',
      createdAt: new Date().toISOString(),
      expiresAt: future,
    },
    paymentHistory: [],
    ...overrides,
  };
}

beforeEach(() => {
  jest.clearAllMocks();
});

test('renders invoice, simulated QR disclaimer, countdown, and processes payment success', async () => {
  const pending = baseInvoice();
  const paid = baseInvoice({
    booking: { ...pending.booking, status: 'CONFIRMED' },
    hold: { ...pending.hold, status: 'CONVERTED' },
    payment: { ...pending.payment, status: 'PAID' },
    paymentHistory: [{ ...pending.payment, status: 'PAID' }],
  });
  (api.bookings.getPayment as jest.Mock).mockResolvedValue({ data: pending });
  (api.bookings.simulatePayment as jest.Mock).mockResolvedValue({ data: paid });

  render(<InvoicePaymentView bookingId={42} />);

  expect(await screen.findByRole('heading', { name: 'BK202612040042' })).toBeInTheDocument();
  expect(screen.getByText('SIMULATED PAYMENT - NOT A REAL TRANSACTION')).toBeInTheDocument();
  expect(screen.getByText('Full Body Massage')).toBeInTheDocument();
  expect(screen.getByText('Herbal Foot Soak')).toBeInTheDocument();
  expect(screen.getByTestId('hold-countdown')).toBeInTheDocument();
  expect(screen.getByRole('img', { name: /BK202612040042/ })).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'Simulate Payment' }));
  await waitFor(() => expect(api.bookings.simulatePayment).toHaveBeenCalledWith(42, expect.objectContaining({
    outcome: 'success',
    amount: 600000,
    transactionRef: 'SIM-BK202612040042-01-ABCD',
  })));
  expect(await screen.findByText('Booking confirmed')).toBeInTheDocument();
});

test('handles simulated payment failure and retry while hold remains active', async () => {
  const pending = baseInvoice();
  const failed = baseInvoice({
    payment: { ...pending.payment, status: 'FAILED', failureReason: 'Simulated decline' },
  });
  const retried = baseInvoice({
    payment: { ...pending.payment, attemptNumber: 2, transactionRef: 'SIM-BK202612040042-02-EFGH', status: 'PENDING' },
  });
  (api.bookings.getPayment as jest.Mock).mockResolvedValue({ data: pending });
  (api.bookings.simulatePayment as jest.Mock).mockResolvedValue({ data: failed });
  (api.bookings.createPaymentAttempt as jest.Mock).mockResolvedValue({ data: retried });

  render(<InvoicePaymentView bookingId={42} />);
  await screen.findByRole('button', { name: 'Simulate Payment Failure' });
  fireEvent.click(screen.getByRole('button', { name: 'Simulate Payment Failure' }));

  expect(await screen.findByText('Simulated payment failed')).toBeInTheDocument();
  expect(screen.getByText('Simulated decline')).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'Retry Payment' }));
  await waitFor(() => expect(api.bookings.createPaymentAttempt).toHaveBeenCalledWith(42));
  expect(await screen.findByText('SIM-BK202612040042-02-EFGH')).toBeInTheDocument();
});

test('renders expired hold state when backend reports EXPIRED', async () => {
  const pending = baseInvoice();
  const expired = baseInvoice({
    booking: { ...pending.booking, status: 'EXPIRED' },
    hold: { ...pending.hold, status: 'EXPIRED' },
    payment: { ...pending.payment, status: 'EXPIRED' },
  });
  (api.bookings.getPayment as jest.Mock).mockResolvedValue({ data: expired });

  render(<InvoicePaymentView bookingId={42} />);
  expect(await screen.findByText('Payment hold expired')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Choose another available time' })).toHaveAttribute('href', '/dashboard?shopId=1');
});
