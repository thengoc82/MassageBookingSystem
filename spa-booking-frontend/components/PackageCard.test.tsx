import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import PackageCard from './PackageCard';
import { api } from '@/lib/api';
import type { MembershipPackage } from '@/types';

jest.mock('@/lib/api', () => ({ api: { packages: { action: jest.fn(), get: jest.fn() } } }));

const base: MembershipPackage = {
  packageId: 1, code: 'PK202612050001', phoneNumber: '0987654321', shopId: 1, courseId: 1, courseName: 'Full body',
  planDays: 30, slotTime: '10:00', therapistId: null, therapistGender: null, startDate: '2026-12-06',
  endDate: '2027-01-04', discountPercent: 20, price: 7200000, dayPrice: 240000, status: 'active', paid: true,
  paymentMethod: 'cash', bonusTicketsTotal: 1, bonusTicketsLeft: 1, holdDaysUsed: 0, holdDaysLeft: 60,
  canTransfer: true, usedDays: 2, remainingDays: 28, refundAmount: null, refundIfCancelledNow: 6720000, skippedDates: [],
};

function setup(pkg: Partial<MembershipPackage> = {}) {
  const onChanged = jest.fn();
  render(<LocaleProvider><PackageCard pkg={{ ...base, ...pkg }} onChanged={onChanged} /></LocaleProvider>);
  return onChanged;
}

beforeEach(() => jest.clearAllMocks());

test('shows balances for an active package', () => {
  setup();
  expect(screen.getByTestId('days-left')).toHaveTextContent('28');
  expect(screen.getByTestId('tickets-left')).toHaveTextContent('1/1');
  expect(screen.getByRole('button', { name: /hold package|bảo lưu gói/i })).toBeInTheDocument();
});

test('an unpaid QR package shows simulated QR checkout link and offers no hold or transfer', () => {
  setup({ status: 'pending', paid: false, paymentMethod: 'qr', paymentStatus: 'UNPAID' });
  expect(screen.getByTestId('package-payment')).toHaveTextContent(/chưa thanh toán|unpaid/i);
  expect(screen.getByRole('link', { name: /complete simulated payment|hoàn tất thanh toán mô phỏng/i })).toHaveAttribute('href', '/packages/1/pay');
  expect(screen.queryByRole('button', { name: /hold package|bảo lưu gói/i })).toBeNull();
  expect(screen.queryByRole('button', { name: /^transfer$|^chuyển nhượng$/i })).toBeNull();
});

test('cancelling asks with the refund amount and calls the API only when confirmed', async () => {
  jest.mocked(api.packages.action).mockResolvedValue({ data: { ...base, status: 'cancelled', refundAmount: 6720000 } } as never);
  const confirm = jest.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  const onChanged = setup();
  fireEvent.click(screen.getByRole('button', { name: /cancel package|hủy gói/i }));
  expect(confirm.mock.calls[0][0]).toMatch(/6[.,]720[.,]000/);
  expect(api.packages.action).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: /cancel package|hủy gói/i }));
  await waitFor(() => expect(api.packages.action).toHaveBeenCalledWith(1, 'cancel', {}));
  await waitFor(() => expect(onChanged).toHaveBeenCalled());
  confirm.mockRestore();
});

test('a hold sends the start date and number of days', async () => {
  jest.mocked(api.packages.action).mockResolvedValue({ data: { ...base, holdDaysLeft: 53 } } as never);
  setup();
  fireEvent.click(screen.getByRole('button', { name: /hold package|bảo lưu gói/i }));
  fireEvent.change(screen.getByLabelText(/^from|^từ ngày/i), { target: { value: '2026-12-20' } });
  fireEvent.change(screen.getByLabelText(/^days|^số ngày$/i), { target: { value: '7' } });
  fireEvent.submit(screen.getByLabelText(/^from|^từ ngày/i).closest('form')!);
  await waitFor(() => expect(api.packages.action).toHaveBeenCalledWith(1, 'hold', { fromDate: '2026-12-20', days: 7 }));
});

test('the ticket button is disabled when none are left', () => {
  setup({ bonusTicketsLeft: 0 });
  expect(screen.getByRole('button', { name: /use a bonus ticket|dùng vé tặng/i })).toBeDisabled();
});
