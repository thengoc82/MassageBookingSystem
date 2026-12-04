import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import LinkedPhones from './LinkedPhones';
import { api } from '@/lib/api';

jest.mock('@/lib/api', () => ({
  api: {
    profile: { get: jest.fn(), link: jest.fn() },
    bookings: { requestAccessCode: jest.fn() },
  },
}));

const profile = (phones: string[]) => ({
  data: { phones: phones.map((phoneNumber, index) => ({ phoneNumber, isOwner: index === 0 })), maxPhones: 5 },
});

beforeEach(() => jest.clearAllMocks());

function setup(onLinked = jest.fn()) {
  render(<LocaleProvider><LinkedPhones phone="0987654321" onLinked={onLinked} /></LocaleProvider>);
  return onLinked;
}

test('lists the linked numbers and marks the main one', async () => {
  jest.mocked(api.profile.get).mockResolvedValue(profile(['0987654321', '0911222333']) as never);
  setup();
  expect(await screen.findByText(/0911222333/)).toBeInTheDocument();
  expect(screen.getByText(/0987654321 · (main number|số chính)/i)).toBeInTheDocument();
});

test('renders nothing when the profile cannot load', async () => {
  jest.mocked(api.profile.get).mockRejectedValue(new Error('down'));
  setup();
  await waitFor(() => expect(api.profile.get).toHaveBeenCalled());
  expect(screen.queryByTestId('linked-phones')).toBeNull();
});

test('links a number with the code sent to it', async () => {
  jest.mocked(api.profile.get).mockResolvedValue(profile(['0987654321']) as never);
  jest.mocked(api.bookings.requestAccessCode).mockResolvedValue({} as never);
  jest.mocked(api.profile.link).mockResolvedValue({} as never);
  const onLinked = setup();
  fireEvent.click(await screen.findByRole('button', { name: /link another number|liên kết số khác/i }));
  fireEvent.change(screen.getByLabelText(/phone number to link|số điện thoại cần liên kết/i), { target: { value: '0911 222 333' } });
  fireEvent.click(screen.getByRole('button', { name: /send code|gửi mã/i }));
  await waitFor(() => expect(api.bookings.requestAccessCode).toHaveBeenCalledWith('0911222333'));

  const code = await screen.findByLabelText(/code sent to|mã đã gửi tới/i);
  const submit = screen.getByRole('button', { name: /link number|liên kết số$/i });
  expect(submit).toBeDisabled();
  fireEvent.change(code, { target: { value: '123456' } });
  fireEvent.click(submit);
  await waitFor(() => expect(api.profile.link).toHaveBeenCalledWith('0911222333', '123456'));
  await waitFor(() => expect(onLinked).toHaveBeenCalled());
});

test('rejects a malformed number before asking for a code', async () => {
  jest.mocked(api.profile.get).mockResolvedValue(profile(['0987654321']) as never);
  setup();
  fireEvent.click(await screen.findByRole('button', { name: /link another number|liên kết số khác/i }));
  fireEvent.change(screen.getByLabelText(/phone number to link|số điện thoại cần liên kết/i), { target: { value: '12ab' } });
  fireEvent.click(screen.getByRole('button', { name: /send code|gửi mã/i }));
  expect(await screen.findByRole('alert')).toBeInTheDocument();
  expect(api.bookings.requestAccessCode).not.toHaveBeenCalled();
});

test('hides the add button once the profile is full', async () => {
  jest.mocked(api.profile.get).mockResolvedValue(profile(['0900000001', '0900000002', '0900000003', '0900000004', '0900000005']) as never);
  setup();
  await screen.findByText(/0900000005/);
  expect(screen.queryByRole('button', { name: /link another number|liên kết số khác/i })).toBeNull();
});
