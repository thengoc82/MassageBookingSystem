import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { LocaleProvider, useLocale } from '@/contexts/LocaleContext';
import Page from './page';
import { api } from '@/lib/api';

jest.mock('@/components/RequireAuth', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
jest.mock('@/components/AdminSidebar', () => ({ __esModule: true, default: () => null }));
jest.mock('@/lib/api', () => ({
  api: {
    shops: { getAll: jest.fn(), getCourses: jest.fn() },
    admin: {
      suggestStaffTransfers: jest.fn(), getStaffTransfers: jest.fn(),
      requestStaffTransfer: jest.fn(), decideStaffTransfer: jest.fn(), getTherapists: jest.fn(),
    },
  },
}));

const transfer = (overrides = {}) => ({
  transferId: 7, therapistId: 3, therapistName: 'Visitor', therapistGender: 'Female',
  fromShopId: 2, fromShopName: 'Second Spa', toShopId: 1, toShopName: 'Test Spa',
  date: '2026-12-10', startTime: '12:00', endTime: '13:00', travelMinutes: 45, status: 'pending',
  holdExpiresAt: new Date(Date.now() + 25 * 60000).toISOString(), requestedBy: 'manager', decidedBy: null, ...overrides,
});

function setup(transfers: unknown[] = []) {
  jest.mocked(api.shops.getAll).mockResolvedValue({ data: [{ shopId: 1, shopName: 'Test Spa' }] } as never);
  jest.mocked(api.shops.getCourses).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.admin.getTherapists).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.admin.getStaffTransfers).mockResolvedValue({ data: transfers } as never);
  render(<LocaleProvider><Page /></LocaleProvider>);
}

beforeEach(() => { localStorage.clear(); jest.clearAllMocks(); });

function LanguageSwitch() {
  const { setLocale } = useLocale();
  return <button onClick={() => setLocale('en')}>Switch to English</button>;
}

test('finds staff for a branch and requests a transfer', async () => {
  setup();
  jest.mocked(api.admin.suggestStaffTransfers).mockResolvedValue({
    data: [{ therapistId: 3, name: 'Visitor', gender: 'Female', fromShopId: 2, fromShopName: 'Second Spa', travelMinutes: 45 }],
  } as never);
  jest.mocked(api.admin.requestStaffTransfer).mockResolvedValue({ data: transfer() } as never);
  await screen.findByRole('option', { name: 'Test Spa' });
  fireEvent.change(within(screen.getByRole('form', { name: /find staff|tìm nhân viên/i })).getAllByRole('combobox')[0], { target: { value: '1' } });
  fireEvent.change(screen.getByLabelText('Lý do điều chuyển'), { target: { value: 'Thiếu nhân viên' } });
  fireEvent.click(screen.getByRole('button', { name: /find staff|tìm nhân viên/i }));
  const suggestion = await screen.findByTestId('suggestion');
  expect(within(suggestion).getByText(/second spa/i)).toBeInTheDocument();
  expect(api.admin.suggestStaffTransfers).toHaveBeenCalledWith(1, expect.objectContaining({ startTime: '12:00', duration: '60' }));
  fireEvent.click(within(suggestion).getByRole('button', { name: /request transfer|yêu cầu điều động/i }));
  await waitFor(() => expect(api.admin.requestStaffTransfer).toHaveBeenCalledWith(expect.objectContaining({ therapistId: 3, toShopId: 1, duration: 60 })));
});

test('assignment page updates labels when the language changes', async () => {
  jest.mocked(api.shops.getAll).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.shops.getCourses).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.admin.getTherapists).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.admin.getStaffTransfers).mockResolvedValue({ data: [] } as never);
  render(<LocaleProvider><LanguageSwitch /><Page /></LocaleProvider>);
  expect(await screen.findByRole('heading', { name: 'Điều chuyển nhân viên tạm thời' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Switch to English' }));
  expect(screen.getByRole('heading', { name: 'Temporary Assignment' })).toBeInTheDocument();
  expect(screen.getByText('Destination branch')).toBeInTheDocument();
});

test('a held request shows its countdown and can be approved or rejected', async () => {
  setup([transfer()]);
  jest.mocked(api.admin.decideStaffTransfer).mockResolvedValue({ data: transfer({ status: 'approved' }) } as never);
  const row = await screen.findByTestId('transfer');
  expect(within(row).getByTestId('hold-timer').textContent).toMatch(/^2[45]:\d\d$/);
  fireEvent.click(within(row).getByRole('button', { name: /^approve$|^duyệt$/i }));
  await waitFor(() => expect(api.admin.decideStaffTransfer).toHaveBeenCalledWith(7, 'approve'));
  expect(within(row).getByRole('button', { name: /^reject$|^từ chối$/i })).toBeInTheDocument();
});

test('an expired hold can still be approved but not rejected', async () => {
  setup([transfer({ status: 'expired', holdExpiresAt: null })]);
  const row = await screen.findByTestId('transfer');
  expect(within(row).getByRole('button', { name: /^approve$|^duyệt$/i })).toBeInTheDocument();
  expect(within(row).queryByRole('button', { name: /^reject$|^từ chối$/i })).toBeNull();
});

test('shows the reason when approving fails', async () => {
  setup([transfer()]);
  jest.mocked(api.admin.decideStaffTransfer).mockRejectedValue(new Error('The therapist has a booking during that time'));
  fireEvent.click(await screen.findByRole('button', { name: /^approve$|^duyệt$/i }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Nhân viên đã có lịch hẹn trong thời gian này.');
});

test('rejecting an assignment asks for confirmation', async () => {
  const confirm = jest.spyOn(window, 'confirm').mockReturnValue(false);
  setup([transfer()]);
  const row = await screen.findByTestId('transfer');
  fireEvent.click(within(row).getByRole('button', { name: 'Từ chối' }));
  expect(confirm).toHaveBeenCalledWith('Từ chối yêu cầu điều chuyển này?');
  expect(api.admin.decideStaffTransfer).not.toHaveBeenCalled();
  confirm.mockRestore();
});

test('displays actual home branch name for employees instead of raw ID', async () => {
  jest.mocked(api.shops.getAll).mockResolvedValue({ data: [{ shopId: 1, shopName: 'Test Spa' }] } as never);
  jest.mocked(api.shops.getCourses).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.admin.getTherapists).mockResolvedValue({
    data: [{ therapistId: 10, name: 'Lan', shopId: 1, status: 'active' }],
  } as never);
  jest.mocked(api.admin.getStaffTransfers).mockResolvedValue({ data: [] } as never);
  render(<LocaleProvider><Page /></LocaleProvider>);
  expect(await screen.findByText(/Chi nhánh gốc: Test Spa/)).toBeInTheDocument();
});

test('shows message when no branches are available on transfers page', async () => {
  jest.mocked(api.shops.getAll).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.shops.getCourses).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.admin.getTherapists).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.admin.getStaffTransfers).mockResolvedValue({ data: [] } as never);
  render(<LocaleProvider><Page /></LocaleProvider>);
  expect(await screen.findByText('Không có chi nhánh nào.')).toBeInTheDocument();
});
