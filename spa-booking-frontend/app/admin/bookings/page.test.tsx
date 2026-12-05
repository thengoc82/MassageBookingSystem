import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import AdminBookingsPage from './page';
import { api } from '@/lib/api';

jest.mock('next/navigation', () => ({ useRouter: () => ({ push: jest.fn(), replace: jest.fn() }) }));
jest.mock('lucide-react', () => ({ Search: () => <span /> }));
jest.mock('@/components/RequireAuth', () => ({
  __esModule: true,
  default: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));
jest.mock('@/components/AdminSidebar', () => ({
  __esModule: true,
  default: () => <div>Sidebar</div>,
}));
jest.mock('@/lib/api', () => ({
  api: {
    admin: {
      getBookings: jest.fn(),
      cancelBooking: jest.fn(),
      checkinBooking: jest.fn(),
      checkoutBooking: jest.fn(),
      collectCashPayment: jest.fn(),
    },
  },
}));

const baseBookings = [
  {
    bookingId: 1,
    bookingCode: 'BK001',
    shopId: 1,
    shopName: 'Downtown Spa',
    phoneNumber: '0901111111',
    customerName: 'Nguyen Van A',
    bookingDate: '2026-12-04',
    startTime: '10:00',
    endTime: '11:00',
    numberOfPeople: 1,
    therapistName: 'Linh',
    services: [{ courseId: 1, courseName: 'Full Body Massage' }],
    addOns: [{ courseId: 2, courseName: 'Herbal Tea' }],
    status: 'CONFIRMED',
    totalAmount: 500000,
    amountDue: 500000,
    paymentMethod: 'PAY_AT_COUNTER',
    paymentStatus: 'unpaid',
  },
  {
    bookingId: 2,
    bookingCode: 'BK002',
    shopId: 1,
    shopName: 'Downtown Spa',
    phoneNumber: '0902222222',
    customerName: 'Tran Thi B',
    bookingDate: '2026-12-04',
    startTime: '11:00',
    endTime: '12:00',
    numberOfPeople: 1,
    therapistName: 'Mai',
    services: [{ courseId: 1, courseName: 'Full Body Massage' }],
    addOns: [],
    status: 'CHECKED_IN',
    totalAmount: 500000,
    amountDue: 500000,
    paymentMethod: 'PAY_AT_COUNTER',
    paymentStatus: 'unpaid',
  },
  {
    bookingId: 3,
    bookingCode: 'BK003',
    shopId: 1,
    shopName: 'Downtown Spa',
    phoneNumber: '0903333333',
    customerName: 'Le Van C',
    bookingDate: '2026-12-04',
    startTime: '09:00',
    endTime: '10:00',
    numberOfPeople: 1,
    therapistName: 'An',
    services: [{ courseId: 1, courseName: 'Full Body Massage' }],
    addOns: [{ courseId: 2, courseName: 'Hot Stone' }],
    status: 'COMPLETED',
    totalAmount: 600000,
    amountDue: 600000,
    paymentMethod: 'PAY_AT_COUNTER',
    paymentStatus: 'unpaid',
  },
  {
    bookingId: 4,
    bookingCode: 'BK004',
    shopId: 1,
    shopName: 'Downtown Spa',
    phoneNumber: '0904444444',
    customerName: 'Pham Thi D',
    bookingDate: '2026-12-04',
    startTime: '08:00',
    endTime: '09:00',
    numberOfPeople: 1,
    therapistName: 'Hoa',
    services: [{ courseId: 1, courseName: 'Full Body Massage' }],
    addOns: [],
    status: 'COMPLETED',
    totalAmount: 500000,
    amountDue: 500000,
    paymentMethod: 'QR',
    paymentStatus: 'paid',
  },
];

beforeEach(() => {
  jest.clearAllMocks();
});

test('renders 3-column Kanban with Check-in, Complete service, and cash collection dialog', async () => {
  jest.mocked(api.admin.getBookings)
    .mockResolvedValueOnce({ data: baseBookings } as never)
    .mockResolvedValueOnce({
      data: baseBookings.map(b => (b.bookingId === 3 ? { ...b, paymentStatus: 'paid' } : b)),
    } as never);
  jest.mocked(api.admin.collectCashPayment).mockResolvedValue({ data: { status: 'paid' } } as never);

  render(<LocaleProvider><AdminBookingsPage /></LocaleProvider>);

  // Reserved & Checked-in action buttons
  expect(await screen.findByRole('button', { name: 'Check-in' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /complete service|hoàn thành dịch vụ/i })).toBeInTheDocument();

  // Completed QR-paid booking shows Paid + QR and no Pay button
  expect(screen.getByTestId('payment-badge-4')).toHaveTextContent(/paid|đã thanh toán/i);
  expect(screen.getByTestId('payment-method-4')).toHaveTextContent('QR');
  expect(screen.queryByTestId('kanban-pay-btn-4')).toBeNull();

  // Completed PAY_AT_COUNTER unpaid booking shows Unpaid + Pay button
  expect(screen.getByTestId('payment-badge-3')).toHaveTextContent(/unpaid|chưa thanh toán/i);
  const payBtn = screen.getByTestId('kanban-pay-btn-3');
  fireEvent.click(payBtn);

  // Confirmation dialog shows all required fields
  const dialog = await screen.findByRole('dialog');
  expect(dialog).toHaveTextContent('BK003');
  expect(dialog).toHaveTextContent('Le Van C');
  expect(dialog).toHaveTextContent('Downtown Spa');
  expect(dialog).toHaveTextContent('Full Body Massage, Hot Stone');
  expect(dialog).toHaveTextContent(/cash at counter|tiền mặt tại quầy/i);

  // Confirm cash payment
  fireEvent.click(screen.getByTestId('kanban-confirm-cash-btn'));
  await waitFor(() => expect(api.admin.collectCashPayment).toHaveBeenCalledWith(3, expect.anything()));
  await waitFor(() => expect(screen.getByTestId('payment-badge-3')).toHaveTextContent(/paid|đã thanh toán/i));
  expect(screen.getByTestId('payment-method-3')).toHaveTextContent(/cash at counter|tiền mặt tại quầy/i);
  expect(screen.queryByTestId('kanban-pay-btn-3')).toBeNull();
});
