import { render, screen, waitFor } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import PaymentPanel from './PaymentPanel';
import { api } from '@/lib/api';

jest.mock('@/lib/api', () => ({
  api: {
    bookings: { getBill: jest.fn(), getPaymentQuote: jest.fn(), createPayment: jest.fn() },
    admin: { confirmPayment: jest.fn() },
  },
}));

const base = {
  billNumber: null, provisional: true, status: 'unpaid', subtotal: 300000, tier: 'Bronze', tierDiscount: 0,
  pointsUsed: 0, pointsDiscount: 0, amount: 300000, method: null, payment: null, earned: null,
  booking: { bookingId: 1, status: 'Booked', numberOfPeople: 1 },
  lines: [{ name: 'Full body', duration: 60, price: 300000, personIndex: 1 }],
};
const quote = { amount: 300000, pointsBalance: 0, maxPoints: 0, willEarnRewardPoints: 3000 };

function setup(customerView: boolean) {
  return render(<LocaleProvider><PaymentPanel bookingId={1} customerView={customerView} /></LocaleProvider>);
}

beforeEach(() => {
  jest.mocked(api.bookings.getPaymentQuote).mockResolvedValue(quote as never);
});

test('shows an unpaid provisional bill and the payment methods', async () => {
  jest.mocked(api.bookings.getBill).mockResolvedValue(base as never);
  setup(true);
  expect(await screen.findByTestId('payment-status')).toHaveTextContent(/unpaid|chưa thanh toán/i);
  expect(screen.getAllByRole('radio')).toHaveLength(3);
  expect(screen.queryByRole('button', { name: /record payment received|ghi nhận đã thu tiền/i })).toBeNull();
});

test('only staff see the record-payment button', async () => {
  jest.mocked(api.bookings.getBill).mockResolvedValue(base as never);
  setup(false);
  expect(await screen.findByRole('button', { name: /record payment received|ghi nhận đã thu tiền/i })).toBeInTheDocument();
});

test('a paid bill becomes a receipt with points earned and no payment form', async () => {
  jest.mocked(api.bookings.getBill).mockResolvedValue({
    ...base, status: 'paid', provisional: false, billNumber: 'HD-1', method: 'cash', earned: { rewardPoints: 3000 },
  } as never);
  setup(true);
  expect(await screen.findByTestId('points-earned')).toHaveTextContent('3000');
  await waitFor(() => expect(screen.queryAllByRole('radio')).toHaveLength(0));
});
