import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import Page from './page';
import { api } from '@/lib/api';

jest.mock('@/components/RequireAuth', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
jest.mock('@/components/AdminSidebar', () => ({ __esModule: true, default: () => null }));
jest.mock('@/lib/api', () => ({ api: { admin: { getProfile: jest.fn(), unlinkPhone: jest.fn() } } }));

const two = { data: { phones: [{ phoneNumber: '0987654321', isOwner: true }, { phoneNumber: '0911222333', isOwner: false }], maxPhones: 5 } };
const one = { data: { phones: [{ phoneNumber: '0987654321', isOwner: true }], maxPhones: 5 } };

test('looks up a phone and unlinks one by its number', async () => {
  jest.mocked(api.admin.getProfile).mockResolvedValueOnce(two as never).mockResolvedValueOnce(one as never);
  jest.mocked(api.admin.unlinkPhone).mockResolvedValue({} as never);
  jest.spyOn(window, 'confirm').mockReturnValue(true);
  render(<LocaleProvider><Page /></LocaleProvider>);
  fireEvent.change(screen.getByLabelText(/phone number|số điện thoại/i), { target: { value: '0987 654 321' } });
  fireEvent.click(screen.getByRole('button', { name: /look up|tra cứu/i }));
  await screen.findByText('0911222333');
  expect(api.admin.getProfile).toHaveBeenCalledWith('0987654321');
  fireEvent.click(screen.getAllByRole('button', { name: /unlink|bỏ liên kết/i })[1]);
  await waitFor(() => expect(api.admin.unlinkPhone).toHaveBeenCalledWith('0911222333'));
  await waitFor(() => expect(screen.queryByText('0911222333')).toBeNull());
});
