import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import PaymentPanel from './PaymentPanel';
import { api } from '@/lib/api';

jest.mock('@/lib/api', () => ({
  api: {
    bookings: { getBill: jest.fn(), getPaymentQuote: jest.fn(), createPayment: jest.fn() },
    admin: { confirmPayment: jest.fn(), collectCashPayment: jest.fn() },
  },
}));

const base = {
  billNumber: null, provisional: true, status: 'unpaid', subtotal: 300000, tier: 'Bronze', tierDiscount: 0,
  pointsUsed: 0, pointsDiscount: 0, amount: 300000, method: null, paymentMethod: 'PAY_AT_COUNTER' as const,
  payment: null, earned: null,
  booking: {
    bookingId: 1, bookingCode: 'BK001', status: 'CONFIRMED', numberOfPeople: 1,
    phoneNumber: '0901234567', customerName: 'Nguyen Van A',
  },
  lines: [{ name: 'Full body', duration: 60, price: 300000, personIndex: 1 }],
};

function setup(customerView: boolean) {
  return render(<LocaleProvider><PaymentPanel bookingId={1} customerView={customerView} /></LocaleProvider>);
}

beforeEach(() => {
  jest.clearAllMocks();
});

test('customer view is read-only and never shows payment buttons or bank transfer', async () => {
  jest.mocked(api.bookings.getBill).mockResolvedValue(base as never);
  setup(true);
  expect(await screen.findByTestId('payment-status')).toHaveTextContent(/unpaid|chưa thanh toán/i);
  expect(screen.getByTestId('payment-method-display')).toHaveTextContent(/pay at counter|thanh toán tại quầy/i);
  expect(screen.queryAllByRole('radio')).toHaveLength(0);
  expect(screen.queryByTestId('admin-collect-cash-btn')).toBeNull();
  expect(screen.queryByRole('button', { name: /pay now|thanh toán ngay/i })).toBeNull();
});

test('staff can collect cash for PAY_AT_COUNTER booking via confirmation dialog', async () => {
  jest.mocked(api.bookings.getBill).mockResolvedValue(base as never);
  jest.mocked(api.admin.collectCashPayment).mockResolvedValue({
    ...base,
    status: 'paid',
    provisional: false,
    billNumber: 'HD-1',
    method: 'cash',
    paymentMethod: 'PAY_AT_COUNTER',
  } as never);

  setup(false);
  const payBtn = await screen.findByTestId('admin-collect-cash-btn');
  fireEvent.click(payBtn);

  const dialog = await screen.findByRole('dialog');
  expect(dialog).toHaveTextContent('BK001');
  expect(dialog).toHaveTextContent('Nguyen Van A');
  expect(dialog).toHaveTextContent(/tiền mặt tại quầy|cash at counter/i);

  fireEvent.click(screen.getByTestId('confirm-cash-collection-btn'));
  await waitFor(() => expect(api.admin.collectCashPayment).toHaveBeenCalledWith(1, expect.anything()));
  expect(await screen.findByTestId('payment-status')).toHaveTextContent(/paid|đã thanh toán/i);
  expect(screen.queryByTestId('admin-collect-cash-btn')).toBeNull();
});

test('paid QR booking shows Paid and never shows cash collection button to staff', async () => {
  jest.mocked(api.bookings.getBill).mockResolvedValue({
    ...base, status: 'paid', provisional: false, billNumber: 'HD-1', method: 'qr',
    paymentMethod: 'QR', earned: { rewardPoints: 3000 },
  } as never);
  setup(false);
  expect(await screen.findByTestId('points-earned')).toHaveTextContent('3000');
  expect(screen.getByTestId('payment-status')).toHaveTextContent(/paid|đã thanh toán/i);
  expect(screen.queryByTestId('admin-collect-cash-btn')).toBeNull();
});
