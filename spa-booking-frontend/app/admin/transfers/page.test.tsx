import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import Page from './page';
import { api } from '@/lib/api';

jest.mock('@/components/RequireAuth', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
jest.mock('@/components/AdminSidebar', () => ({ __esModule: true, default: () => null }));
jest.mock('@/lib/api', () => ({
  api: {
    shops: { getAll: jest.fn() },
    admin: {
      suggestStaffTransfers: jest.fn(), getStaffTransfers: jest.fn(),
      requestStaffTransfer: jest.fn(), decideStaffTransfer: jest.fn(),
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
  jest.mocked(api.shops.getAll).mockResolvedValue({ data: [{ shopId: 1, name: 'Test Spa' }] } as never);
  jest.mocked(api.admin.getStaffTransfers).mockResolvedValue({ data: transfers } as never);
  render(<LocaleProvider><Page /></LocaleProvider>);
}

beforeEach(() => jest.clearAllMocks());

test('finds staff for a branch and requests a transfer', async () => {
  setup();
  jest.mocked(api.admin.suggestStaffTransfers).mockResolvedValue({
    data: [{ therapistId: 3, name: 'Visitor', gender: 'Female', fromShopId: 2, fromShopName: 'Second Spa', travelMinutes: 45 }],
  } as never);
  jest.mocked(api.admin.requestStaffTransfer).mockResolvedValue({ data: transfer() } as never);
  await screen.findByRole('option', { name: 'Test Spa' });
  fireEvent.change(screen.getByRole('combobox'), { target: { value: '1' } });
  fireEvent.click(screen.getByRole('button', { name: /find staff|tìm nhân viên/i }));
  const suggestion = await screen.findByTestId('suggestion');
  expect(within(suggestion).getByText(/second spa/i)).toBeInTheDocument();
  expect(api.admin.suggestStaffTransfers).toHaveBeenCalledWith(1, expect.objectContaining({ startTime: '12:00', duration: '60' }));
  fireEvent.click(within(suggestion).getByRole('button', { name: /request transfer|yêu cầu điều động/i }));
  await waitFor(() => expect(api.admin.requestStaffTransfer).toHaveBeenCalledWith(expect.objectContaining({ therapistId: 3, toShopId: 1, duration: 60 })));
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
  expect(await screen.findByRole('alert')).toHaveTextContent('The therapist has a booking during that time');
});
