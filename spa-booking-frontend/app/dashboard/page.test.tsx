import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import DashboardPage from './page';
import { api } from '@/lib/api';
import { localDateStr } from '@/lib/dates';

const mockPush = jest.fn();
jest.mock('next/navigation', () => ({ useRouter: () => ({ push: mockPush }) }));
jest.mock('@/components/TherapistGantt', () => function MockGantt({ shopId, date, duration, gender, selectionMode, courseIds, selectedTherapistIds, onSelectSlot }: {
  shopId: number; date: string; duration: number; gender?: string; selectionMode: string; courseIds?: number[]; selectedTherapistIds?: number[];
  onSelectSlot: (time: string, therapistId: number) => void;
}) {
  return <div data-testid="gantt">{shopId}: {duration}, {date}, {gender || 'any'}, {selectionMode}, {courseIds?.join(',')}, {selectedTherapistIds?.join('+')}
    <button onClick={() => onSelectSlot('10:00', selectionMode === 'therapist' ? 9 : 0)}>Choose 10:00</button>
  </div>;
});

test('profile entry keeps a chosen therapist until an incompatible add-on is explained', async () => {
  window.history.pushState({}, '', '/dashboard?shopId=7&therapistId=9');
  (api.shops.getAll as jest.Mock).mockResolvedValue({ data: [{ shopId: 7, shopName: 'Shop', openTime: '09:00', closeTime: '21:00' }] });
  (api.shops.getCourses as jest.Mock).mockResolvedValue({ data: [
    { courseId: 1, courseName: 'Main', courseType: 'main', durations: [{ duration: 60, price: 100 }] },
    { courseId: 2, courseName: 'Extra', courseType: 'addon', durations: [{ duration: 15, price: 50 }] },
  ] });
  (api.therapists.getProfile as jest.Mock).mockResolvedValue({ data: { therapistId: 9, shopId: 7, name: 'Anna', courseIds: [1] } });
  render(<DashboardPage />);
  await waitFor(() => expect(screen.getByTestId('gantt')).toHaveTextContent('therapist, 1, 9'));
  fireEvent.click(within(screen.getByTestId('booking-row-addons-guests')).getByText('None'));
  fireEvent.click(screen.getByRole('checkbox', { name: 'Extra' }));
  expect(screen.getByRole('alert')).toHaveTextContent('not qualified');
  expect(screen.queryByTestId('gantt')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'View other qualified therapists' }));
  expect(screen.getByTestId('gantt')).toHaveTextContent('75');
  expect(screen.getByTestId('gantt')).toHaveTextContent('1,2');
});

test('a profile-linked therapist stays selected when the guest count grows', async () => {
  window.history.pushState({}, '', '/dashboard?shopId=7&therapistId=9');
  (api.shops.getAll as jest.Mock).mockResolvedValue({ data: [{ shopId: 7, shopName: 'Shop', openTime: '09:00', closeTime: '21:00' }] });
  (api.shops.getCourses as jest.Mock).mockResolvedValue({ data: [
    { courseId: 1, courseName: 'Main', courseType: 'main', durations: [{ duration: 60, price: 100 }] },
  ] });
  (api.therapists.getProfile as jest.Mock).mockResolvedValue({ data: { therapistId: 9, shopId: 7, name: 'Anna', courseIds: [1] } });
  render(<DashboardPage />);
  await waitFor(() => expect(screen.getByTestId('gantt')).toHaveTextContent('therapist, 1, 9'));
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Guests' }), { target: { value: '2' } });
  expect(screen.getByTestId('gantt')).toHaveTextContent('therapist, 1, 9');
  fireEvent.click(screen.getByRole('button', { name: 'Choose 10:00' }));
  expect(mockPush.mock.calls.at(-1)?.[0]).toContain('therapistIds=9');
  expect(mockPush.mock.calls.at(-1)?.[0]).not.toContain('therapistId=');
  fireEvent.click(screen.getByRole('radio', { name: 'Any qualified therapist' }));
  expect(screen.getByTestId('gantt')).toHaveTextContent('capacity');
  fireEvent.click(screen.getByRole('button', { name: 'Choose 10:00' }));
  expect(mockPush.mock.calls.at(-1)?.[0]).not.toContain('therapistId');
});
jest.mock('@/lib/api', () => ({ api: { shops: { getAll: jest.fn(), getCourses: jest.fn() }, therapists: { getProfile: jest.fn() } } }));

beforeEach(() => jest.clearAllMocks());

test('preselects the linked shop and adds an add-on to appointment duration', async () => {
  window.history.pushState({}, '', '/dashboard?shopId=2');
  (api.shops.getAll as jest.Mock).mockResolvedValue({ data: [
    { shopId: 1, shopName: 'First', openTime: '09:00', closeTime: '21:00' },
    { shopId: 2, shopName: 'Second', openTime: '09:00', closeTime: '21:00' },
  ] });
  (api.shops.getCourses as jest.Mock).mockResolvedValue({ data: [
    { courseId: 1, courseName: 'Main', courseType: 'main', durations: [{ duration: 30, price: 100 }] },
    { courseId: 2, courseName: 'Extra', courseType: 'addon', durations: [{ duration: 15, price: 50 }] },
  ] });
  render(<DashboardPage />);
  expect(await screen.findByTestId('gantt')).toHaveTextContent('2: 30');
  expect(within(screen.getByTestId('booking-row-branch-date')).getByRole('combobox', { name: 'Branch' })).toHaveValue('2');
  expect(within(screen.getByTestId('booking-row-service-duration')).getByRole('combobox', { name: 'Service' })).toHaveValue('1');
  expect(within(screen.getByTestId('booking-row-therapist')).getByRole('radio', { name: 'Any qualified therapist' })).toBeChecked();
  fireEvent.click(within(screen.getByTestId('booking-row-addons-guests')).getByText('None'));
  fireEvent.click(screen.getByRole('checkbox', { name: 'Extra' }));
  expect(screen.getByTestId('gantt')).toHaveTextContent('2: 45');
  expect(screen.queryByRole('option', { name: '60 min' })).not.toBeInTheDocument();
});

test('sends the local date and intended preference to the reservation page', async () => {
  window.history.pushState({}, '', '/dashboard');
  (api.shops.getAll as jest.Mock).mockResolvedValue({ data: [
    { shopId: 7, shopName: 'Shop', openTime: '09:00', closeTime: '21:00' },
  ] });
  (api.shops.getCourses as jest.Mock).mockResolvedValue({ data: [
    { courseId: 1, courseName: 'Main', courseType: 'main', durations: [{ duration: 60, price: 100 }] },
  ] });
  render(<DashboardPage />);
  await screen.findByTestId('gantt');
  fireEvent.click(screen.getByRole('button', { name: 'Choose booking date' }));
  fireEvent.click(screen.getByRole('button', { name: String(new Date().getDate()) }));
  expect(screen.getByTestId('gantt')).toHaveTextContent(localDateStr());

  fireEvent.change(screen.getByRole('combobox', { name: 'Gender preference' }), { target: { value: 'Female' } });
  expect(screen.getByTestId('gantt')).toHaveTextContent('Female, capacity');
  fireEvent.click(screen.getByRole('button', { name: 'Choose 10:00' }));
  expect(mockPush).toHaveBeenLastCalledWith(expect.stringContaining(`date=${localDateStr()}`));
  expect(mockPush).toHaveBeenLastCalledWith(expect.stringContaining('therapistGender=Female'));
  expect(new URL(mockPush.mock.calls.at(-1)?.[0], 'http://localhost').searchParams.get('selectedCourses')).toBe(JSON.stringify([{ courseId: 1, duration: 60, price: 100 }]));

  fireEvent.click(screen.getByRole('radio', { name: 'Choose someone' }));
  fireEvent.click(screen.getByRole('button', { name: 'Choose 10:00' }));
  expect(mockPush).toHaveBeenLastCalledWith(expect.stringContaining('therapistId=9'));
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Guests' }), { target: { value: '2' } });
  fireEvent.click(screen.getByRole('button', { name: 'Choose 10:00' }));
  expect(mockPush.mock.calls.at(-1)?.[0]).not.toContain('therapistId=');
  expect(mockPush.mock.calls.at(-1)?.[0]).toContain('people=2');
});

test('guests above the branch bed count get a notice and can book the rest later', async () => {
  window.history.pushState({}, '', '/dashboard?shopId=7');
  (api.shops.getAll as jest.Mock).mockResolvedValue({ data: [{ shopId: 7, shopName: 'Shop', openTime: '09:00', closeTime: '21:00', bedCount: 3 }] });
  (api.shops.getCourses as jest.Mock).mockResolvedValue({ data: [
    { courseId: 1, courseName: 'Main', courseType: 'main', durations: [{ duration: 60, price: 100 }] },
  ] });
  render(<DashboardPage />);
  await screen.findByTestId('gantt');
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Guests' }), { target: { value: '5' } });
  expect(screen.getByRole('alert')).toHaveTextContent('3 beds');
  expect(screen.queryByTestId('gantt')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Book 3 guests now' }));
  expect(screen.getByTestId('gantt')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Choose 10:00' }));
  const params = new URL(mockPush.mock.calls.at(-1)?.[0], 'http://localhost').searchParams;
  expect(params.get('people')).toBe('3');
  expect(params.get('remaining')).toBe('2');
});

test('rejects a non-numeric guest count', async () => {
  window.history.pushState({}, '', '/dashboard?shopId=7');
  (api.shops.getAll as jest.Mock).mockResolvedValue({ data: [{ shopId: 7, shopName: 'Shop', openTime: '09:00', closeTime: '21:00' }] });
  (api.shops.getCourses as jest.Mock).mockResolvedValue({ data: [
    { courseId: 1, courseName: 'Main', courseType: 'main', durations: [{ duration: 60, price: 100 }] },
  ] });
  render(<DashboardPage />);
  await screen.findByTestId('gantt');
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Guests' }), { target: { value: '0' } });
  expect(screen.getByRole('alert')).toHaveTextContent('whole number of guests');
  expect(screen.queryByTestId('gantt')).not.toBeInTheDocument();
});
