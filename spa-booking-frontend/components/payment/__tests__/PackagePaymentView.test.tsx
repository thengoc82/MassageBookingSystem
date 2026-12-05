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
    },
  },
}));

const pendingInvoice = (overrides: Partial<PackagePaymentInvoice> = {}): PackagePaymentInvoice => ({
  simulated: false,
  paymentProvider: 'sepay',
  paymentEnvironment: 'test',
  disclaimer: 'SEPAY TEST MODE - SANDBOX TRANSACTION',
  bank: {
    bankName: 'Vietcombank',
    bankCode: 'VCB',
    accountNumber: '9988776655',
    accountHolder: 'AN NHIEN SPA',
    transferContent: 'SPPK20261204000901ABCD',
    amount: 7200000,
    qrImageUrl: 'https://qr.sepay.vn/img?acc=9988776655&bank=VCB&amount=7200000&des=SPPK20261204000901ABCD',
  },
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
    transactionRef: 'SPPK20261204000901ABCD',
    amount: 7200000,
    currency: 'VND',
    status: 'PENDING',
    attemptNumber: 1,
    qrPayload: '{}',
    failureReason: null,
    simulated: false,
    disclaimer: null,
    createdAt: new Date().toISOString(),
    processedAt: null,
    expiresAt: new Date(Date.now() + 600_000).toISOString(),
  },
  paymentHistory: [],
  ...overrides,
});

beforeEach(() => jest.clearAllMocks());

test('renders SePay QR bank-transfer panel without simulated UI and updates on confirmed payment', async () => {
  const paid = pendingInvoice({
    bank: null,
    package: { ...pendingInvoice().package, status: 'active', paid: true, paymentStatus: 'PAID' },
    payment: { ...pendingInvoice().payment!, status: 'PAID' },
  });
  (api.packages.getPayment as jest.Mock)
    .mockResolvedValueOnce({ data: pendingInvoice() })
    .mockResolvedValueOnce({ data: paid });

  render(<LocaleProvider><PackagePaymentView packageId={9} /></LocaleProvider>);

  expect(await screen.findByTestId('sepay-qr-panel')).toBeInTheDocument();
  expect(screen.getByText('Monthly care')).toBeInTheDocument();
  expect(screen.getByText('9988776655')).toBeInTheDocument();
  expect(screen.getByText('SPPK20261204000901ABCD')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /simulate payment/i })).not.toBeInTheDocument();
  expect(screen.queryByText(/SIMULATED PAYMENT/i)).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: /refresh payment status|cập nhật trạng thái thanh toán/i }));
  expect(await screen.findByText(/package activated|đã kích hoạt gói dịch vụ/i)).toBeInTheDocument();
});

test('allows retrying after expired or failed payment attempt', async () => {
  const failed = pendingInvoice({
    bank: null,
    payment: { ...pendingInvoice().payment!, status: 'FAILED', failureReason: 'Transfer expired' },
  });
  const retried = pendingInvoice({
    payment: { ...pendingInvoice().payment!, attemptNumber: 2, transactionRef: 'SPPK20261204000902EFGH' },
    bank: {
      ...pendingInvoice().bank!,
      transferContent: 'SPPK20261204000902EFGH',
    },
  });
  (api.packages.getPayment as jest.Mock).mockResolvedValue({ data: failed });
  (api.packages.createPaymentAttempt as jest.Mock).mockResolvedValue({ data: retried });

  render(<LocaleProvider><PackagePaymentView packageId={9} /></LocaleProvider>);

  expect(await screen.findByText('Transfer expired')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: /retry payment|thử thanh toán lại/i }));
  await waitFor(() => expect(api.packages.createPaymentAttempt).toHaveBeenCalledWith(9));
  expect(await screen.findByText('SPPK20261204000902EFGH')).toBeInTheDocument();
});
