import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import { api, clearCustomerBookingAccess, getCustomerBookingAccess } from '@/lib/api';
import PackagesPage from './page';

jest.mock('next/navigation', () => ({
  useRouter: () => ({ push: jest.fn(), replace: jest.fn(), prefetch: jest.fn(), back: jest.fn() }),
}));

jest.mock('@/lib/api', () => ({
  api: {
    packages: { plans: jest.fn(), list: jest.fn(), create: jest.fn() },
    shops: { getAll: jest.fn(), getCourses: jest.fn() },
  },
  getCustomerBookingAccess: jest.fn(),
  clearCustomerBookingAccess: jest.fn(),
}));

beforeEach(() => {
  jest.clearAllMocks();
  jest.mocked(getCustomerBookingAccess).mockReturnValue({ phone: '0987654321', token: 'expired-token' });
  jest.mocked(api.packages.plans).mockResolvedValue({ data: [{ days: 30, price: 7200000, dayPrice: 240000, baseDayPrice: 300000, discountPercent: 20, bonusTickets: 1 }] } as never);
  jest.mocked(api.packages.list).mockResolvedValue({ data: [] } as never);
  jest.mocked(api.shops.getAll).mockResolvedValue({ data: [{ shopId: 1, shopName: 'Test Spa', name: 'Test Spa' }] } as never);
  jest.mocked(api.shops.getCourses).mockResolvedValue({ data: [{ courseId: 5, courseName: 'Full body', durations: [{ duration: 60 }] }] } as never);
});

test('expired customer access on purchase removes the form and prompts phone verification', async () => {
  jest.mocked(api.packages.create).mockRejectedValue({ status: 401, message: 'Access token expired' });

  render(<LocaleProvider><PackagesPage /></LocaleProvider>);
  await screen.findByRole('option', { name: 'Test Spa' });
  fireEvent.change(screen.getByLabelText(/^(branch|chi nhánh)/i), { target: { value: '1' } });
  await screen.findByRole('option', { name: 'Full body' });
  fireEvent.submit(screen.getByRole('form', { name: /buy a package|mua gói/i }));

  await waitFor(() => expect(api.packages.create).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(clearCustomerBookingAccess).toHaveBeenCalledTimes(1));
  expect(screen.queryByRole('form', { name: /buy a package|mua gói/i })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: /verify on my bookings|xác minh tại lịch hẹn của tôi/i })).toHaveAttribute('href', '/my-bookings');
});

test('expired customer access while loading packages removes the purchase form', async () => {
  jest.mocked(api.packages.list).mockRejectedValue({ status: 401, message: 'Access token expired' });

  render(<LocaleProvider><PackagesPage /></LocaleProvider>);

  await waitFor(() => expect(clearCustomerBookingAccess).toHaveBeenCalledTimes(1));
  expect(screen.queryByRole('form', { name: /buy a package|mua gói/i })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: /verify on my bookings|xác minh tại lịch hẹn của tôi/i })).toHaveAttribute('href', '/my-bookings');
});
