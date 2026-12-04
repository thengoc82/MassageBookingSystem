import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { LocaleProvider, useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import Page from './page';

jest.mock('@/components/RequireAuth', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
jest.mock('@/components/AdminSidebar', () => ({ __esModule: true, default: () => null }));
jest.mock('@/components/AdminPackageForm', () => ({ __esModule: true, default: () => null }));
jest.mock('@/lib/api', () => ({ api: { admin: {
  getPackages: jest.fn(), getPackagePlans: jest.fn(), savePackagePlan: jest.fn(),
  getPackagePlanPurchases: jest.fn(), getPackage: jest.fn(), updatePackage: jest.fn(), confirmPackage: jest.fn(),
} } }));

const plan = { planId: 1, name: 'Monthly care', description: '', days: 30, baseDayPrice: 300000,
  discountPercent: 20, price: 7200000, bonusTickets: 1, sessionMinutes: 60, dayPrice: 240000, isActive: true };

function LanguageSwitch() {
  const { setLocale } = useLocale();
  return <button onClick={() => setLocale('en')}>Switch to English</button>;
}

beforeEach(() => {
  localStorage.clear();
  jest.clearAllMocks();
  jest.mocked(api.admin.getPackages).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.admin.getPackagePlans).mockResolvedValue({ data: [plan] } as never);
  jest.mocked(api.admin.savePackagePlan).mockResolvedValue({ data: { ...plan, price: 8000000 } } as never);
  jest.mocked(api.admin.getPackagePlanPurchases).mockResolvedValue({ data: [] } as never);
});

test('admin edits a saleable definition and can inspect its purchases', async () => {
  render(<LocaleProvider><Page /></LocaleProvider>);
  await screen.findAllByText('Monthly care');
  fireEvent.click(screen.getByRole('button', { name: 'Chỉnh sửa gói dịch vụ' }));
  const form = screen.getByRole('form', { name: 'Chỉnh sửa gói' });
  fireEvent.change(within(form).getByLabelText('Giá gói (VND)'), { target: { value: '8000000' } });
  fireEvent.click(within(form).getByRole('button', { name: 'Lưu gói' }));
  await waitFor(() => expect(api.admin.savePackagePlan).toHaveBeenCalledWith(
    expect.objectContaining({ name: 'Monthly care', price: 8000000 }), 1));
  fireEvent.click(screen.getByRole('button', { name: 'Chỉnh sửa gói dịch vụ' }));
  fireEvent.click(within(screen.getByRole('form', { name: 'Chỉnh sửa gói' })).getByRole('button', { name: 'Xem khách đã mua' }));
  await waitFor(() => expect(api.admin.getPackagePlanPurchases).toHaveBeenCalledWith(1));
});

test('package management updates its labels when the language changes', async () => {
  render(<LocaleProvider><LanguageSwitch /><Page /></LocaleProvider>);
  expect(await screen.findByRole('heading', { name: 'Quản lý gói dịch vụ' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Switch to English' }));
  expect(screen.getByRole('heading', { name: 'Package Management' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Add package' })).toBeInTheDocument();
});

test('deactivating a plan asks for confirmation before saving', async () => {
  const confirm = jest.spyOn(window, 'confirm').mockReturnValue(false);
  render(<LocaleProvider><Page /></LocaleProvider>);
  await screen.findAllByText('Monthly care');
  fireEvent.click(screen.getByRole('button', { name: 'Chỉnh sửa gói dịch vụ' }));
  const form = screen.getByRole('form', { name: 'Chỉnh sửa gói' });
  fireEvent.click(within(form).getByRole('checkbox', { name: 'Đang hoạt động' }));
  fireEvent.click(within(form).getByRole('button', { name: 'Lưu gói' }));
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining('Monthly care'));
  expect(api.admin.savePackagePlan).not.toHaveBeenCalled();
  confirm.mockRestore();
});

test('package selector loads customers for the selected plan and handles switching and empty states', async () => {
  const secondPlan = { ...plan, planId: 2, name: 'Quarterly care', days: 90 };
  jest.mocked(api.admin.getPackagePlans).mockResolvedValue({ data: [plan, secondPlan] } as never);
  jest.mocked(api.admin.getPackagePlanPurchases)
    .mockResolvedValueOnce({
      data: [{
        packageId: 11, planId: 1, code: 'PK202612010001', phoneNumber: '0901234567',
        shopId: 1, courseId: 5, courseName: 'Full body', planDays: 30, slotTime: '10:00',
        therapistId: null, therapistGender: null, startDate: '2026-12-01', endDate: '2026-12-31',
        createdAt: '2026-12-01T08:00:00', discountPercent: 20, price: 7200000, dayPrice: 240000,
        status: 'active', paid: true, paymentMethod: 'cash', bonusTicketsTotal: 1, bonusTicketsLeft: 1,
        holdDaysUsed: 0, holdDaysLeft: 60, canTransfer: true, usedDays: 5, remainingDays: 25,
        refundAmount: null, skippedDates: [],
      }],
    } as never)
    .mockResolvedValueOnce({ data: [] } as never);

  render(<LocaleProvider><Page /></LocaleProvider>);
  await screen.findAllByText('Monthly care');
  expect(screen.getByText('Vui lòng chọn gói dịch vụ để xem danh sách khách hàng')).toBeInTheDocument();

  const selector = screen.getByRole('combobox', { name: 'Chọn gói dịch vụ' });
  fireEvent.change(selector, { target: { value: '1' } });
  await waitFor(() => expect(api.admin.getPackagePlanPurchases).toHaveBeenCalledWith(1));
  expect(await screen.findByText('0901234567')).toBeInTheDocument();
  expect(screen.getByText('25')).toBeInTheDocument();

  fireEvent.change(selector, { target: { value: '2' } });
  await waitFor(() => expect(api.admin.getPackagePlanPurchases).toHaveBeenCalledWith(2));
  expect(await screen.findByText('Chưa có khách hàng mua gói dịch vụ này')).toBeInTheDocument();
});

test('package selector displays error state when loading customers fails', async () => {
  jest.mocked(api.admin.getPackagePlanPurchases).mockRejectedValueOnce(new Error('Network error'));
  render(<LocaleProvider><Page /></LocaleProvider>);
  await screen.findAllByText('Monthly care');
  fireEvent.change(screen.getByRole('combobox', { name: 'Chọn gói dịch vụ' }), { target: { value: '1' } });
  expect(await screen.findByRole('alert')).toHaveTextContent('Không tải được danh sách khách đã mua.');
});
