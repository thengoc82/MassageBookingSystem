import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import PackagePaymentView from '../PackagePaymentView';
import { api } from '@/lib/api';
import type { PackagePaymentInvoice } from '@/types';

jest.mock('@/lib/api', () => ({
  api: {
    packages: {
      getPayment: jest.fn(),
      createPaymentAttempt: jest.fn(),
      simulatePayment: jest.fn(),
    },
  },
}));

const pendingInvoice = (overrides: Partial<PackagePaymentInvoice> = {}): PackagePaymentInvoice => ({
  simulated: true,
  disclaimer: 'SIMULATED PAYMENT - NOT A REAL TRANSACTION',
  package: {
    packageId: 9,
    planId: 1,
    planName: 'Monthly care',
    planDescription: '30-day wellness pass',
    code: 'PK202612040009',
    phoneNumber: '0987654321',
    shopId: 1,
    shopName: 'Quận 1 Spa',
    courseId: 5,
    courseName: 'Full body',
    planDays: 30,
    slotTime: '10:00',
    therapistId: null,
    therapistGender: null,
    startDate: '2026-12-10',
    endDate: '2027-01-08',
    discountPercent: 20,
    price: 7200000,
    dayPrice: 240000,
    status: 'pending',
    paid: false,
    paymentStatus: 'UNPAID',
    paymentMethod: 'qr',
    bonusTicketsTotal: 1,
    bonusTicketsLeft: 1,
    holdDaysUsed: 0,
    holdDaysLeft: 60,
    canTransfer: true,
    usedDays: 0,
    remainingDays: 30,
    refundAmount: null,
    skippedDates: [],
  },
  payment: {
    paymentId: 12,
    bookingId: null,
    packageId: 9,
    holdId: null,
    transactionRef: 'SIM-PK202612040009-01-ABCD',
    amount: 7200000,
    currency: 'VND',
    status: 'PENDING',
    attemptNumber: 1,
    qrPayload: '{"type":"SIMULATED_QR_PAYMENT","transactionRef":"SIM-PK202612040009-01-ABCD"}',
    failureReason: null,
    simulated: true,
    disclaimer: 'SIMULATED PAYMENT - NOT A REAL TRANSACTION',
    createdAt: new Date().toISOString(),
    processedAt: null,
    expiresAt: new Date(Date.now() + 600_000).toISOString(),
  },
  paymentHistory: [],
  ...overrides,
});

beforeEach(() => jest.clearAllMocks());

test('renders simulated QR payment screen and activates package on success', async () => {
  const paid = pendingInvoice({
    package: { ...pendingInvoice().package, status: 'active', paid: true, paymentStatus: 'PAID' },
    payment: { ...pendingInvoice().payment!, status: 'PAID' },
  });
  (api.packages.getPayment as jest.Mock).mockResolvedValue({ data: pendingInvoice() });
  (api.packages.simulatePayment as jest.Mock).mockResolvedValue({ data: paid });

  render(<LocaleProvider><PackagePaymentView packageId={9} /></LocaleProvider>);

  expect(await screen.findByText('SIMULATED PAYMENT - NOT A REAL TRANSACTION')).toBeInTheDocument();
  expect(screen.getByText('Monthly care')).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: /^simulate payment$|^mô phỏng thanh toán$/i }));
  await waitFor(() => expect(api.packages.simulatePayment).toHaveBeenCalledWith(9, expect.objectContaining({
    outcome: 'success',
    amount: 7200000,
    transactionRef: 'SIM-PK202612040009-01-ABCD',
  })));
  expect(await screen.findByText(/package activated|đã kích hoạt gói dịch vụ/i)).toBeInTheDocument();
});

test('allows retrying after simulated QR payment failure', async () => {
  const failed = pendingInvoice({
    payment: { ...pendingInvoice().payment!, status: 'FAILED', failureReason: 'Simulated payment declined' },
  });
  const retried = pendingInvoice({
    payment: { ...pendingInvoice().payment!, attemptNumber: 2, transactionRef: 'SIM-PK202612040009-02-EFGH' },
  });
  (api.packages.getPayment as jest.Mock).mockResolvedValue({ data: failed });
  (api.packages.createPaymentAttempt as jest.Mock).mockResolvedValue({ data: retried });

  render(<LocaleProvider><PackagePaymentView packageId={9} /></LocaleProvider>);

  expect(await screen.findByText('Simulated payment declined')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: /retry payment|thử thanh toán lại/i }));
  await waitFor(() => expect(api.packages.createPaymentAttempt).toHaveBeenCalledWith(9));
  expect(await screen.findByText('SIM-PK202612040009-02-EFGH')).toBeInTheDocument();
});
