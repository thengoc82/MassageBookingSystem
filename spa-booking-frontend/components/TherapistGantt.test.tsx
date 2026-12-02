import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import TherapistGantt from './TherapistGantt';
import { api } from '@/lib/api';

jest.mock('@/lib/api', () => ({ api: { shops: { getAvailableSlots: jest.fn() } } }));

const props = { shopId: 7, date: '2030-12-10', duration: 60, numberOfPeople: 1 };
const therapists = [
  { therapistId: 9, name: 'Anna', gender: 'Female' },
  { therapistId: 10, name: 'John', gender: 'Male' },
];

beforeEach(() => jest.clearAllMocks());

test('only lets a group select a time with enough capacity', async () => {
  const select = jest.fn();
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ therapists, data: [
    { startTime: '10:00', endTime: '11:00', availableCapacity: 1, availableTherapistIds: [9] },
    { startTime: '10:15', endTime: '11:15', availableCapacity: 2, availableTherapistIds: [9, 10] },
  ] });
  render(<TherapistGantt {...props} numberOfPeople={2} selectionMode="capacity" onSelectSlot={select} />);
  expect(await screen.findByRole('button', { name: '10:00 unavailable' })).toBeDisabled();
  expect(screen.getByText('Available staff')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Book 10:15' }));
  expect(select).toHaveBeenCalledWith('10:15', 0);
});

test('keeps named-therapist selection tied to the available therapist ID', async () => {
  const select = jest.fn();
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ therapists, data: [
    { startTime: '10:00', endTime: '11:00', availableCapacity: 1, availableTherapistIds: [9] },
  ] });
  render(<TherapistGantt {...props} selectionMode="therapist" onSelectSlot={select} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Book Anna at 10:00' }));
  expect(screen.getByRole('button', { name: 'John unavailable at 10:00' })).toBeDisabled();
  expect(select).toHaveBeenCalledWith('10:00', 9);
});

test('requests course-qualified slots and shows qualified capacity', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ therapists: [therapists[0]], data: [
    { startTime: '10:00', endTime: '11:15', availableCapacity: 1, availableTherapistIds: [9] },
  ] });
  render(<TherapistGantt {...props} duration={75} courseIds={[11, 20]} selectionMode="capacity" />);
  const button = await screen.findByRole('button', { name: 'Book 10:00' });
  expect(button).toHaveTextContent('1');
  expect(api.shops.getAvailableSlots).toHaveBeenCalledWith(7, expect.objectContaining({ duration: '75', courseIds: '11,20' }));
});

test('profile-linked selection only permits the preselected therapist', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ therapists, data: [
    { startTime: '10:00', endTime: '11:00', availableCapacity: 2, availableTherapistIds: [9, 10] },
  ] });
  const select = jest.fn();
  render(<TherapistGantt {...props} selectedTherapistIds={[9]} selectionMode="therapist" onSelectSlot={select} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Book Anna at 10:00' }));
  expect(select).toHaveBeenCalledWith('10:00', 9);
  expect(screen.queryByRole('button', { name: 'Book John at 10:00' })).not.toBeInTheDocument();
});

test('passes the gender filter and explains empty availability', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ therapists: [therapists[0]], data: [
    { startTime: '10:00', endTime: '11:00', availableCapacity: 0, availableTherapistIds: [] },
  ] });
  render(<TherapistGantt {...props} gender="Female" selectionMode="capacity" />);
  expect(await screen.findByText('No available times match this selection. Choose another date or preference.')).toBeInTheDocument();
  expect(api.shops.getAvailableSlots).toHaveBeenCalledWith(7, expect.objectContaining({ gender: 'Female' }));
});

test('shows API errors and can retry availability', async () => {
  (api.shops.getAvailableSlots as jest.Mock)
    .mockRejectedValueOnce(new Error('Offline'))
    .mockResolvedValueOnce({ therapists, data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 1, availableTherapistIds: [9] }] });
  render(<TherapistGantt {...props} selectionMode="capacity" />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Offline');
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Book 10:00' })).toBeEnabled());
});

test('colours existing bookings red and explains full beds without exposing customer data', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({
    therapists,
    therapistShifts: { 9: [{ startTime: '09:00', endTime: '21:00' }], 10: [{ startTime: '09:00', endTime: '21:00' }] },
    therapistBusy: { 9: [{ startTime: '10:00', endTime: '11:00' }], 10: [] },
    beds: [{ bedId: 1, shopId: 7, name: 'Bed 1', status: 'active' }],
    bedBusy: { 1: [{ startTime: '10:00', endTime: '11:00' }] },
    data: [
      { startTime: '09:00', endTime: '10:00', availableCapacity: 1, availableTherapistIds: [9, 10], availableBedCount: 1 },
      { startTime: '10:00', endTime: '11:00', availableCapacity: 0, availableTherapistIds: [], availableBedCount: 0 },
      { startTime: '11:00', endTime: '12:00', availableCapacity: 1, availableTherapistIds: [9, 10], availableBedCount: 1 },
    ],
  });
  render(<TherapistGantt {...props} selectionMode="therapist" />);
  const booked = await screen.findAllByText('Booked');
  expect(booked.length).toBeGreaterThan(0);
  expect(booked[0].closest('[title]')).toHaveClass('bg-booked');
  // John (10) has no booking but every bed is taken at 10:00 for the full session.
  expect(screen.getByRole('button', { name: 'John unavailable at 10:00' })).toHaveAttribute('title', 'No beds left');
  expect(screen.getByRole('button', { name: 'Book John at 09:00' })).toBeEnabled();
  fireEvent.click(screen.getByRole('tab', { name: /By bed/ }));
  expect(screen.getByText('Bed 1')).toBeInTheDocument();
});

test('a group only sees times when every chosen therapist is free and can pick up to one per guest', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ therapists, data: [
    { startTime: '10:00', endTime: '11:00', availableCapacity: 2, availableTherapistIds: [9] },
    { startTime: '10:15', endTime: '11:15', availableCapacity: 2, availableTherapistIds: [9, 10] },
  ] });
  const select = jest.fn();
  const change = jest.fn();
  render(<TherapistGantt {...props} numberOfPeople={2} maxSelectable={2} staffPicker selectionMode="therapist"
    selectedTherapistIds={[9, 10]} onSelectedTherapistIdsChange={change} onSelectSlot={select} />);
  expect(await screen.findByRole('button', { name: 'Book Anna at 10:15' })).toBeEnabled();
  expect(screen.getByRole('button', { name: 'Anna unavailable at 10:00' })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'John unavailable at 10:00' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Book John at 10:15' }));
  expect(select).toHaveBeenCalledWith('10:15', 10);

  fireEvent.click(screen.getAllByRole('button', { pressed: true })[0]);
  expect(change).toHaveBeenCalledWith([10]);
});

test('the staff picker limits choices to the number of guests', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ therapists, data: [
    { startTime: '10:00', endTime: '11:00', availableCapacity: 2, availableTherapistIds: [9, 10] },
  ] });
  const change = jest.fn();
  render(<TherapistGantt {...props} numberOfPeople={1} maxSelectable={1} staffPicker selectionMode="therapist"
    selectedTherapistIds={[9]} onSelectedTherapistIdsChange={change} />);
  const john = (await screen.findAllByRole('button', { pressed: false }))[0];
  fireEvent.click(john);
  expect(change).toHaveBeenCalledWith([10]);
});

const bedRes = (data: object[]) => ({
  therapists,
  beds: [
    { bedId: 1, shopId: 7, name: 'Bed 1', status: 'active' },
    { bedId: 2, shopId: 7, name: 'Bed 2', status: 'active' },
  ],
  bedBusy: { 1: [{ startTime: '10:00', endTime: '11:00' }] },
  therapistBusy: {},
  data,
});

test('any-therapist mode shows one row per bed and clicking a free cell picks that bed', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue(bedRes([
    { startTime: '09:00', endTime: '10:00', availableCapacity: 2, availableTherapistIds: [9, 10], availableBedCount: 2 },
    { startTime: '10:00', endTime: '11:00', availableCapacity: 1, availableTherapistIds: [9, 10], availableBedCount: 1 },
  ]));
  const select = jest.fn();
  render(<TherapistGantt {...props} selectionMode="capacity" onSelectSlot={select} />);
  expect(await screen.findByText('Bed 1')).toBeInTheDocument();
  expect(screen.getByText('Bed 2')).toBeInTheDocument();
  expect(screen.queryByText('Available staff')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Book Bed 2 at 10:00' }));
  expect(select).toHaveBeenCalledWith('10:00', 0, [2]);
  expect(screen.getAllByText('Booked').length).toBeGreaterThan(0);
});

test('a bed cell is blocked when no qualified therapist is free, and a group ticks beds', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue(bedRes([
    { startTime: '09:00', endTime: '10:00', availableCapacity: 2, availableTherapistIds: [9, 10], availableBedCount: 2 },
    { startTime: '11:00', endTime: '12:00', availableCapacity: 0, availableTherapistIds: [], availableBedCount: 2 },
  ]));
  const select = jest.fn();
  const change = jest.fn();
  render(<TherapistGantt {...props} numberOfPeople={2} selectionMode="capacity" selectedBedIds={[1, 2]}
    onSelectedBedIdsChange={change} onSelectSlot={select} />);
  expect(await screen.findByRole('button', { name: 'Bed 1 unavailable at 11:00' })).toHaveAttribute('title', 'No qualified therapist is free');
  fireEvent.click(screen.getByRole('button', { name: 'Book Bed 2 at 09:00' }));
  expect(select).toHaveBeenCalledWith('09:00', 0, [1, 2]);
  fireEvent.click(screen.getByRole('checkbox', { name: 'Select Bed 1' }));
  expect(change).toHaveBeenCalledWith([2]);
});
