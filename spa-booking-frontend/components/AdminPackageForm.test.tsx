import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import AdminPackageForm from './AdminPackageForm';
import MyPackages from './MyPackages';
import { api } from '@/lib/api';

const mockReplace = jest.fn();
jest.mock('next/navigation', () => ({ useRouter: () => ({ replace: mockReplace }) }));

jest.mock('next/link', () => ({ __esModule: true, default: ({ children, href }: { children: React.ReactNode; href: string }) => <a href={href}>{children}</a> }));
jest.mock('@/lib/api', () => ({
  api: {
    admin: { getCustomers: jest.fn(), createPackage: jest.fn() },
    packages: { plans: jest.fn(), list: jest.fn() },
    shops: { getAll: jest.fn(), getCourses: jest.fn() },
  },
}));

beforeEach(() => {
  jest.clearAllMocks();
  jest.mocked(api.admin.getCustomers).mockResolvedValue({ data: [{ customerId: 1, phoneNumber: '0987654321', memberRank: 'Bronze' }] } as never);
  jest.mocked(api.packages.plans).mockResolvedValue({ data: [{ days: 30, price: 7200000, dayPrice: 240000, baseDayPrice: 300000, discountPercent: 20, bonusTickets: 1 }] } as never);
  jest.mocked(api.shops.getAll).mockResolvedValue({ data: [{ shopId: 1, shopName: 'Shinjuku' }] } as never);
  jest.mocked(api.shops.getCourses).mockResolvedValue({ data: [{ courseId: 5, courseName: 'Full body', durations: [{ duration: 60 }] }] } as never);
});

test('admin sells a package to a customer phone', async () => {
  jest.mocked(api.admin.createPackage).mockResolvedValue({} as never);
  const onCreated = jest.fn();
  render(<LocaleProvider><AdminPackageForm onCreated={onCreated} /></LocaleProvider>);
  fireEvent.change(screen.getByLabelText(/customer phone number|số điện thoại khách/i), { target: { value: '0987 654 321' } });
  await screen.findByRole('option', { name: 'Shinjuku' });
  fireEvent.change(screen.getByLabelText(/^(branch|chi nhánh)/i), { target: { value: '1' } });
  await waitFor(() => expect(api.shops.getCourses).toHaveBeenCalled());
  await screen.findByRole('option', { name: 'Full body' });
  fireEvent.click(screen.getByRole('button', { name: /sell package|bán gói/i }));
  await waitFor(() => expect(api.admin.createPackage).toHaveBeenCalledWith(expect.objectContaining({
    phoneNumber: '0987654321', shopId: 1, courseId: 5, planDays: 30, method: 'cash' })));
  await waitFor(() => expect(onCreated).toHaveBeenCalled());
});

test('my packages shows an empty state with a link to buy one', async () => {
  jest.mocked(api.packages.list).mockResolvedValue({ data: [] } as never);
  render(<LocaleProvider><MyPackages phone="0987654321" /></LocaleProvider>);
  expect(await screen.findByText(/no packages yet|chưa có gói/i)).toBeInTheDocument();
  expect(screen.getByRole('link', { name: /buy a package|mua gói/i })).toHaveAttribute('href', '/packages');
});

test('expired staff access while selling a package returns to sign in', async () => {
  localStorage.setItem('access_token', 'expired-token');
  localStorage.setItem('user', JSON.stringify({ role: 'admin' }));
  jest.mocked(api.admin.createPackage).mockRejectedValue({ status: 401, message: 'Access token expired' });

  render(<LocaleProvider><AdminPackageForm onCreated={jest.fn()} /></LocaleProvider>);
  fireEvent.change(screen.getByLabelText(/customer phone number|số điện thoại khách/i), { target: { value: '0987654321' } });
  await screen.findByRole('option', { name: 'Shinjuku' });
  fireEvent.change(screen.getByLabelText(/^(branch|chi nhánh)/i), { target: { value: '1' } });
  await screen.findByRole('option', { name: 'Full body' });
  fireEvent.click(screen.getByRole('button', { name: /sell package|bán gói/i }));

  await waitFor(() => expect(mockReplace).toHaveBeenCalledWith('/login'));
  expect(localStorage.getItem('access_token')).toBeNull();
  expect(localStorage.getItem('user')).toBeNull();
});

test('shows clear Vietnamese message when no branches are available', async () => {
  jest.mocked(api.shops.getAll).mockResolvedValue({ data: [] } as never);
  render(<LocaleProvider><AdminPackageForm onCreated={jest.fn()} /></LocaleProvider>);
  expect(await screen.findByText('Không có chi nhánh nào.')).toBeInTheDocument();
});
