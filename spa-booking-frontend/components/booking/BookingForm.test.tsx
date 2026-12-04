import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import BookingForm from './BookingForm';
import { api } from '@/lib/api';
import { LocaleProvider } from '@/contexts/LocaleContext';
import LanguageSelector from '@/components/LanguageSelector';

jest.mock('@/lib/api', () => ({ api: {
  shops: { getById: jest.fn(), getCourses: jest.fn(), getAvailableSlots: jest.fn(), getTherapists: jest.fn(), getBedAvailability: jest.fn() },
  bookings: { create: jest.fn() },
} }));

const context = { shopId: 7, bookingDate: '2026-12-10', startTime: '10:00', duration: 60, numberOfPeople: 2 };
const courses = [
  { courseId: 11, courseName: 'Full Body Massage', courseType: 'main', durations: [{ duration: 30, price: 3000 }, { duration: 60, price: 6000 }] },
  { courseId: 12, courseName: 'Dry Head Spa', courseType: 'main', durations: [{ duration: 30, price: 3000 }] },
  { courseId: 13, courseName: 'Aromatherapy', courseType: 'main', durations: [{ duration: 15, price: 3500 }] },
];

beforeEach(() => {
  jest.clearAllMocks();
  (api.shops.getById as jest.Mock).mockResolvedValue({ data: { shopId: 7, shopName: 'Shinjuku Store', status: 'Open' } });
  (api.shops.getCourses as jest.Mock).mockResolvedValue({ data: courses });
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 2 }] });
  (api.bookings.create as jest.Mock).mockResolvedValue({ data: { bookingCode: 'BK123' } });
  (api.shops.getTherapists as jest.Mock).mockResolvedValue({ data: [] });
  (api.shops.getBedAvailability as jest.Mock).mockResolvedValue({ data: [] });
});

function fillBooking() {
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 30 minutes, 3,000 VND' }));
  fireEvent.click(screen.getByRole('button', { name: 'Dry Head Spa, 30 minutes, 3,000 VND' }));
  fireEvent.change(screen.getByLabelText(/Phone Number/), { target: { value: '0901234567' } });
}

test('selects multiple courses and requires exact duration and valid phone', async () => {
  render(<BookingForm context={context} />);
  expect(await screen.findByText('Shinjuku Store')).toBeInTheDocument();
  const confirm = screen.getByRole('button', { name: 'Confirm Booking' });
  expect(confirm).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 30 minutes, 3,000 VND' }));
  expect(screen.getByText('Select 30 more minutes to match your reserved duration.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Dry Head Spa, 30 minutes, 3,000 VND' }));
  expect(within(screen.getByRole('region', { name: 'Select Courses' })).getByText('12,000 VND')).toBeInTheDocument();
  expect(confirm).toBeDisabled();
  fireEvent.change(screen.getByLabelText(/Phone Number/), { target: { value: '0901234567' } });
  expect(confirm).toBeEnabled();
  fireEvent.click(screen.getByRole('button', { name: 'Aromatherapy, 15 minutes, 3,500 VND' }));
  expect(screen.getByText('Remove 15 minutes to match your reserved duration.')).toBeInTheDocument();
  expect(confirm).toBeDisabled();
});

test('changing language keeps selected courses and contact details', async () => {
  localStorage.removeItem('massage-booking-language');
  render(<LocaleProvider><LanguageSelector /><BookingForm context={context} /></LocaleProvider>);
  expect(await screen.findByText('Hoàn tất đặt lịch')).toBeInTheDocument();
  await screen.findByText('Full Body Massage');
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 60 phút, 6.000 VND' }));
  fireEvent.change(screen.getByLabelText(/Số điện thoại/), { target: { value: '0901234567' } });
  fireEvent.change(screen.getByLabelText('Ngôn ngữ'), { target: { value: 'en' } });
  expect(screen.getByText('Complete your booking')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Full Body Massage, 60 minutes, 6,000 VND' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByLabelText(/Phone Number/)).toHaveValue('0901234567');
});

test('revalidates availability and retains a selected therapist for one guest', async () => {
  let resolveBooking!: (value: unknown) => void;
  (api.bookings.create as jest.Mock).mockReturnValue(new Promise(resolve => { resolveBooking = resolve; }));
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 2, availableTherapistIds: [9, 10] }] });
  render(<BookingForm context={{ ...context, numberOfPeople: 1, therapistId: 9 }} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.change(screen.getByLabelText(/Special Requests/), { target: { value: 'Quiet room' } });
  const confirm = screen.getByRole('button', { name: 'Confirm Booking' });
  fireEvent.click(confirm);
  fireEvent.click(confirm);
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledTimes(1));
  expect(api.shops.getAvailableSlots).toHaveBeenCalledWith(7, expect.objectContaining({ duration: 60, numberOfPeople: 1, show_therapists: true }));
  expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({
    phoneNumber: '0901234567', duration: 60, notes: 'Quiet room', courseId: 11,
    therapistPreferenceType: 'specific', therapistPreferenceValue: '9',
    services: [{ personIndex: 1, courseId: 11 }, { personIndex: 1, courseId: 12 }],
    selectedCourses: [{ courseId: 11, duration: 30, price: 3000 }, { courseId: 12, duration: 30, price: 3000 }],
  }));
  expect(screen.getByRole('button', { name: 'Confirming...' })).toBeDisabled();
  resolveBooking({ data: { bookingCode: 'BK123' } });
  expect(await screen.findByText('BK123')).toBeInTheDocument();
});

test('sends every selected course for each guest', async () => {
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledTimes(1));
  expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({
    numberOfPeople: 2,
    services: [{ personIndex: 1, courseId: 11 }, { personIndex: 1, courseId: 12 }, { personIndex: 2, courseId: 11 }, { personIndex: 2, courseId: 12 }],
  }));
});

test('sends add-ons and exact catalog prices for every guest', async () => {
  (api.shops.getCourses as jest.Mock).mockResolvedValue({ data: [
    { courseId: 11, courseName: 'Full Body Massage', courseType: 'main', durations: [{ duration: 30, price: 3000 }, { duration: 30, price: 3500 }] },
    { courseId: 20, courseName: 'Head Add-on', courseType: 'addon', durations: [{ duration: 30, price: 1000 }, { duration: 0, price: 500 }] },
  ] });
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 30 minutes, 3,500 VND' }));
  fireEvent.click(screen.getByRole('button', { name: 'Head Add-on, 30 minutes, 1,000 VND' }));
  fireEvent.change(screen.getByLabelText(/Phone Number/), { target: { value: '0901234567' } });
  expect(screen.queryByRole('button', { name: 'Head Add-on, 0 minutes, 500 VND' })).not.toBeInTheDocument();
  expect(within(screen.getByRole('region', { name: 'Select Courses' })).getByText('9,000 VND')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({
    services: [{ personIndex: 1, courseId: 11 }, { personIndex: 2, courseId: 11 }],
    addOns: [{ personIndex: 1, courseId: 20 }, { personIndex: 2, courseId: 20 }],
    selectedCourses: [{ courseId: 11, duration: 30, price: 3500 }, { courseId: 20, duration: 30, price: 1000 }],
  })));
});

test('uses courses chosen before the slot without asking for them again', async () => {
  render(<BookingForm context={{ ...context, selectedCourses: [
    { courseId: 11, duration: 30, price: 3000 },
    { courseId: 12, duration: 30, price: 3000 },
  ] }} />);
  await screen.findByText('Shinjuku Store');
  expect(screen.queryByRole('region', { name: 'Select Courses' })).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText(/Phone Number/), { target: { value: '0901234567' } });
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.shops.getAvailableSlots).toHaveBeenCalledWith(7, expect.objectContaining({ courseIds: '11,12' })));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({ duration: 60,
    selectedCourses: [{ courseId: 11, duration: 30, price: 3000 }, { courseId: 12, duration: 30, price: 3000 }],
  })));
});

test('does not submit when the selected slot is gone', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ data: [] });
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('no longer available');
  expect(api.bookings.create).not.toHaveBeenCalled();
});

test('offers another time after precheck loss without clearing booking details', async () => {
  (api.shops.getAvailableSlots as jest.Mock)
    .mockResolvedValueOnce({ data: [{ startTime: '10:30', endTime: '11:30', availableCapacity: 2 }] })
    .mockResolvedValueOnce({ data: [{ startTime: '10:30', endTime: '11:30', availableCapacity: 2 }] });
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.change(screen.getByLabelText(/Special Requests/), { target: { value: 'Quiet room' } });
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByRole('button', { name: '10:30–11:30' })).toBeInTheDocument();
  expect(api.bookings.create).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: '10:30–11:30' }));
  expect(screen.getByLabelText(/Phone Number/)).toHaveValue('0901234567');
  expect(screen.getByLabelText(/Special Requests/)).toHaveValue('Quiet room');
  expect(screen.getByRole('button', { name: 'Full Body Massage, 30 minutes, 3,000 VND' })).toHaveAttribute('aria-pressed', 'true');
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({
    startTime: '10:30', numberOfPeople: 2, notes: 'Quiet room',
  })));
});

test('recovers from two consecutive POST slot losses with a specific therapist', async () => {
  const slot = (startTime: string, ids: number[]) => ({ startTime, endTime: '11:00', availableCapacity: ids.length, availableTherapistIds: ids });
  // The therapist chooser asks for availability with string params; the submit precheck uses its own, ordered answers.
  const precheck = [
    { data: [slot('10:00', [9]), slot('10:30', [9])] },
    { data: [slot('10:30', [9])] },
    { data: [slot('10:30', [9])] },
    { data: [slot('11:30', [9])] },
    { data: [slot('11:30', [9])] },
  ];
  (api.shops.getAvailableSlots as jest.Mock).mockImplementation((_shop: number, query: Record<string, unknown>) =>
    query.show_therapists === 'true'
      ? Promise.resolve({ data: [slot(String(query.startTime), [9])] })
      : Promise.resolve(precheck.shift()));
  (api.bookings.create as jest.Mock)
    .mockRejectedValueOnce(Object.assign(new Error('Taken'), { code: 'SLOT_UNAVAILABLE' }))
    .mockRejectedValueOnce(Object.assign(new Error('Taken again'), { code: 'SLOT_UNAVAILABLE' }));
  render(<BookingForm context={{ ...context, numberOfPeople: 1, therapistId: 9 }} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  fireEvent.click(await screen.findByRole('button', { name: '10:30–11:00' }));
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  fireEvent.click(await screen.findByRole('button', { name: '11:30–11:00' }));
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByText('Booking confirmed')).toBeInTheDocument();
  expect(api.bookings.create).toHaveBeenCalledTimes(3);
  expect((api.bookings.create as jest.Mock).mock.calls.map(call => call[0].startTime)).toEqual(['10:00', '10:30', '11:30']);
  expect((api.bookings.create as jest.Mock).mock.calls.every(call => call[0].therapistPreferenceValue === '9')).toBe(true);
});

test('submits a gender preference and filters the precheck', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 1 }] });
  render(<BookingForm context={{ ...context, numberOfPeople: 1, therapistGender: 'Female' }} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({
    therapistPreferenceType: 'gender', therapistPreferenceValue: 'Female',
  })));
  expect(api.shops.getAvailableSlots).toHaveBeenCalledWith(7, expect.objectContaining({ gender: 'Female' }));
});

test('explains an availability API error and retries without clearing the form', async () => {
  (api.shops.getAvailableSlots as jest.Mock)
    .mockRejectedValueOnce(new Error('Offline'))
    .mockResolvedValueOnce({ data: [{ startTime: '10:30', endTime: '11:30', availableCapacity: 2 }] });
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByText(/Could not check available times: Offline/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Refresh available times' }));
  expect(await screen.findByRole('button', { name: '10:30–11:30' })).toBeInTheDocument();
  expect(screen.getByLabelText(/Phone Number/)).toHaveValue('0901234567');
  expect(api.bookings.create).not.toHaveBeenCalled();
});

test('refreshes choices after a busy booking confirmation', async () => {
  (api.shops.getAvailableSlots as jest.Mock)
    .mockResolvedValueOnce({ data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 2 }] })
    .mockResolvedValueOnce({ data: [{ startTime: '10:15', endTime: '11:15', availableCapacity: 2 }] });
  (api.bookings.create as jest.Mock).mockRejectedValueOnce(
    Object.assign(new Error('Database busy'), { code: 'BOOKING_CONFLICT' }));
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByText(/Booking confirmation was busy/)).toBeInTheDocument();
  expect(await screen.findByRole('button', { name: '10:15–11:15' })).toBeInTheDocument();
  expect(screen.getByLabelText(/Phone Number/)).toHaveValue('0901234567');
});

test('shows a booking API error and lets the customer retry', async () => {
  (api.bookings.create as jest.Mock).mockRejectedValueOnce(new Error('Service temporarily unavailable'));
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Service temporarily unavailable');
  expect(screen.getByRole('button', { name: 'Confirm Booking' })).toBeEnabled();
});

test('shows a blocked booking rejection without a confirmation and can retry after removal', async () => {
  (api.bookings.create as jest.Mock).mockRejectedValueOnce(
    Object.assign(new Error('Customer on NG List'), { code: 'CUSTOMER_BLOCKED' }));
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Customer on NG List');
  expect(screen.queryByText('Booking confirmed')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Confirm Booking' })).toBeEnabled();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByText('Booking confirmed')).toBeInTheDocument();
});

test('blocks submit and explains an invalid phone number inline', async () => {
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 30 minutes, 3,000 VND' }));
  fireEvent.click(screen.getByRole('button', { name: 'Dry Head Spa, 30 minutes, 3,000 VND' }));
  const phone = screen.getByLabelText(/Phone Number/);
  fireEvent.change(phone, { target: { value: '12345' } });
  fireEvent.blur(phone);
  expect(phone).toHaveAttribute('aria-invalid', 'true');
  expect(screen.getByText('The phone number must have 10-11 digits and start with 0 (or +84).')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Confirm Booking' })).toBeDisabled();
  fireEvent.change(phone, { target: { value: 'abc' } });
  expect(screen.getByText('The phone number can only contain digits.')).toBeInTheDocument();
  fireEvent.change(phone, { target: { value: '+84 901 234 567' } });
  expect(phone).toHaveAttribute('aria-invalid', 'false');
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({ phoneNumber: '0901234567' })));
});

test('blocks a booking date or time that is invalid for the branch', async () => {
  (api.shops.getById as jest.Mock).mockResolvedValue({ data: { shopId: 7, shopName: 'Shinjuku Store', status: 'Open', openTime: '10:00', closeTime: '20:00' } });
  render(<BookingForm context={{ ...context, startTime: '19:30' }} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  expect(await screen.findByText('The session must end before 20:00.')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Confirm Booking' })).toBeDisabled();
});

test('warns that the time is busy and offers the nearest free times', async () => {
  const onRetarget = jest.fn();
  (api.bookings.create as jest.Mock).mockRejectedValueOnce(Object.assign(new Error('No beds'), {
    code: 'NO_BED_AVAILABLE',
    details: { suggestedSlots: [
      { date: '2026-12-10', startTime: '11:00', endTime: '12:00', availableCapacity: 2, availableTherapists: [{ therapistId: 4, name: 'Yuki' }, { therapistId: 5, name: 'Mei' }] },
      { date: '2026-12-11', startTime: '10:00', endTime: '11:00', availableCapacity: 2, availableTherapists: [] },
    ] },
  }));
  render(<BookingForm context={context} onRetarget={onRetarget} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('No beds are left at this time. Please choose another time.');
  expect(api.shops.getAvailableSlots).toHaveBeenCalledTimes(1);
  expect(screen.getByLabelText(/Phone Number/)).toHaveValue('0901234567');
  fireEvent.click(screen.getByRole('button', { name: /11:00–12:00.*with Yuki, Mei/ }));
  expect(onRetarget).toHaveBeenCalledWith({ date: '2026-12-10', startTime: '11:00', therapistIds: [4, 5] });
});

test('says when no free times are nearby and links back to the schedule', async () => {
  (api.bookings.create as jest.Mock).mockRejectedValueOnce(Object.assign(new Error('Taken'), {
    code: 'SLOT_UNAVAILABLE', details: { suggestedSlots: [] },
  }));
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByText(/No free times nearby/)).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Back to the schedule' })).toHaveAttribute('href', '/dashboard?shopId=7');
});

test('shows the chosen therapist and the assigned bed after confirming', async () => {
  (api.shops.getTherapists as jest.Mock).mockResolvedValue({ data: [
    { therapistId: 9, name: 'Yuki Tanaka', gender: 'Female', experienceYears: 6, specialties: 'Aromatherapy, Shiatsu' },
  ] });
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 1, availableTherapistIds: [9] }] });
  (api.bookings.create as jest.Mock).mockResolvedValue({ data: {
    bookingCode: 'BK777', therapistName: 'Yuki Tanaka', therapistAssignments: [{ personIndex: 1, therapistName: 'Yuki Tanaka', bedName: 'Bed 2' }],
  } });
  render(<BookingForm context={{ ...context, numberOfPeople: 1, therapistId: 9 }} />);
  const summary = await screen.findByTestId('staff-summary');
  expect(summary).toHaveTextContent('Yuki Tanaka');
  expect(summary).toHaveTextContent('6 years of experience');
  expect(summary).toHaveTextContent('Aromatherapy, Shiatsu');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByText('BK777')).toBeInTheDocument();
  expect(screen.getByText(/Bed:/)).toHaveTextContent('Bed: Bed 2');
});

test('keeps typed details when the form is re-targeted to another time', async () => {
  const { rerender } = render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.change(screen.getByLabelText(/Special Requests/), { target: { value: 'Quiet room' } });
  rerender(<BookingForm context={{ ...context, startTime: '11:00' }} />);
  expect(await screen.findByRole('button', { name: 'Full Body Massage, 30 minutes, 3,000 VND' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByText('11:00')).toBeInTheDocument();
  expect(screen.getByLabelText(/Phone Number/)).toHaveValue('0901234567');
  expect(screen.getByLabelText(/Special Requests/)).toHaveValue('Quiet room');
});

const bedMap = [
  { bedId: 1, shopId: 7, name: 'Bed 1', status: 'active', isAvailable: true },
  { bedId: 2, shopId: 7, name: 'Bed 2', status: 'active', isAvailable: false },
  { bedId: 3, shopId: 7, name: 'Bed 3', status: 'active', isAvailable: true },
];

test('sends the chosen staff of a group as a list and shows who is chosen', async () => {
  (api.shops.getTherapists as jest.Mock).mockResolvedValue({ data: [
    { therapistId: 4, name: 'Yuki', gender: 'Female', experienceYears: 6, specialties: 'Aromatherapy' },
    { therapistId: 5, name: 'Mei', gender: 'Female' },
  ] });
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({ data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 3, availableTherapistIds: [4, 5, 6] }] });
  render(<BookingForm context={{ ...context, numberOfPeople: 3, therapistIds: [4, 5] }} />);
  const summaries = await screen.findAllByTestId('staff-summary');
  expect(summaries).toHaveLength(2);
  expect(screen.getByText('The other 1 guests are assigned automatically.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 60 minutes, 6,000 VND' }));
  fireEvent.change(screen.getByLabelText(/Phone Number/), { target: { value: '0901234567' } });
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledTimes(1));
  expect(api.shops.getAvailableSlots).toHaveBeenCalledWith(7, expect.objectContaining({ numberOfPeople: 3, show_therapists: true }));
  expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({
    numberOfPeople: 3, therapistPreferenceType: 'specific', therapistPreferenceValue: [4, 5],
  }));
});

test('drops a chosen therapist who is busy at this time and says so', async () => {
  const staff = [
    { therapistId: 4, name: 'Yuki', gender: 'Female' },
    { therapistId: 5, name: 'Mei', gender: 'Female' },
    { therapistId: 6, name: 'Rin', gender: 'Female' },
  ];
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({
    therapists: staff,
    data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 3, availableTherapistIds: [4, 6] }],
  });
  render(<BookingForm context={{ ...context, numberOfPeople: 3, therapistIds: [4, 5] }} />);
  await screen.findByText('Shinjuku Store');
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 60 minutes, 6,000 VND' }));
  expect(await screen.findByText('Some chosen therapists are busy at this time and were removed from your choice.')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /Mei/ })).toBeDisabled();
  expect(screen.getByRole('button', { name: /Mei/ })).toHaveTextContent('Busy at this time');
  expect(screen.getByRole('button', { name: /Yuki/ })).toHaveAttribute('aria-pressed', 'true');
  fireEvent.change(screen.getByLabelText(/Phone Number/), { target: { value: '0901234567' } });
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledTimes(1));
  expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({ therapistPreferenceType: 'specific', therapistPreferenceValue: [4] }));
});

test('offers every qualified therapist, blocks busy ones, and sends the free one chosen', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({
    therapists: [
      { therapistId: 4, name: 'Yuki', gender: 'Female', experienceYears: 6, specialties: 'Aromatherapy' },
      { therapistId: 5, name: 'Mei', gender: 'Female' },
    ],
    data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 1, availableTherapistIds: [5] }],
  });
  render(<BookingForm context={{ ...context, numberOfPeople: 1 }} />);
  await screen.findByText('Shinjuku Store');
  expect(screen.getByRole('radio', { name: 'Any qualified therapist' })).toBeChecked();
  expect(screen.queryByRole('button', { name: /Yuki/ })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('radio', { name: 'Choose someone' }));
  expect(screen.getByText('Choose your courses first to see which therapists are free.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 60 minutes, 6,000 VND' }));
  const yuki = await screen.findByRole('button', { name: /Yuki/ });
  expect(yuki).toBeDisabled();
  expect(yuki).toHaveAttribute('title', 'Busy at this time');
  expect(api.shops.getAvailableSlots).toHaveBeenCalledWith(7, expect.objectContaining({ startTime: '10:00', duration: '60', courseIds: '11', show_therapists: 'true' }));
  fireEvent.click(screen.getByRole('button', { name: /Mei/ }));
  expect(screen.getByRole('button', { name: /Mei/ })).toHaveAttribute('aria-pressed', 'true');
  fireEvent.change(screen.getByLabelText(/Phone Number/), { target: { value: '0901234567' } });
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({
    therapistPreferenceType: 'specific', therapistPreferenceValue: '5',
  })));
});

test('a group picks at most one therapist per guest and sends them as a list', async () => {
  (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({
    therapists: [4, 5, 6].map(id => ({ therapistId: id, name: `Staff ${id}`, gender: 'Female' })),
    data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 3, availableTherapistIds: [4, 5, 6] }],
  });
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  fireEvent.click(screen.getByRole('radio', { name: 'Choose someone' }));
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 60 minutes, 6,000 VND' }));
  fireEvent.click(await screen.findByRole('button', { name: /Staff 6/ }));
  fireEvent.click(screen.getByRole('button', { name: /Staff 4/ }));
  expect(screen.getByRole('button', { name: /Staff 5/ })).toBeDisabled();
  expect(screen.getByText('2 of 2 chosen. Guests without a choice get a therapist automatically.')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText(/Phone Number/), { target: { value: '0901234567' } });
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({ therapistPreferenceValue: [6, 4] })));
});

test('beds chosen on the schedule start selected and busy ones are dropped with a notice', async () => {
  (api.shops.getById as jest.Mock).mockResolvedValue({ data: { shopId: 7, shopName: 'Shinjuku Store', status: 'Open', bedCount: 3 } });
  (api.shops.getBedAvailability as jest.Mock).mockResolvedValue({ data: bedMap });
  render(<BookingForm context={{ ...context, bedIds: [1, 2] }} />);
  await screen.findByText('Choose your bed');
  await waitFor(() => expect(screen.getByRole('button', { name: /Bed 1/ })).toHaveAttribute('aria-pressed', 'true'));
  expect(screen.getByRole('button', { name: /Bed 2/ })).toHaveAttribute('aria-pressed', 'false');
  expect(screen.getByText('Some beds you chose are no longer free at this time and were removed.')).toBeInTheDocument();
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({ bedIds: [1] })));
});

test('keeps preselected free beds without a notice', async () => {
  (api.shops.getById as jest.Mock).mockResolvedValue({ data: { shopId: 7, shopName: 'Shinjuku Store', status: 'Open', bedCount: 3 } });
  (api.shops.getBedAvailability as jest.Mock).mockResolvedValue({ data: bedMap });
  render(<BookingForm context={{ ...context, bedIds: [3, 1] }} />);
  await screen.findByText('Choose your bed');
  await waitFor(() => expect(screen.getByRole('button', { name: /Bed 3/ })).toHaveAttribute('aria-pressed', 'true'));
  expect(screen.queryByText('Some beds you chose are no longer free at this time and were removed.')).not.toBeInTheDocument();
});

test('rejects more preselected beds than guests as incomplete booking details', async () => {
  render(<BookingForm context={{ ...context, numberOfPeople: 1, bedIds: [1, 2] }} />);
  await screen.findByText('Shinjuku Store');
  expect(screen.getByText('Booking details are incomplete. Please select a slot again.')).toBeInTheDocument();
});

test('lets the customer pick free beds, blocks taken ones, and sends bedIds', async () => {
  (api.shops.getById as jest.Mock).mockResolvedValue({ data: { shopId: 7, shopName: 'Shinjuku Store', status: 'Open', bedCount: 3 } });
  (api.shops.getBedAvailability as jest.Mock).mockResolvedValue({ data: bedMap });
  render(<BookingForm context={context} />);
  await screen.findByText('Shinjuku Store');
  expect(await screen.findByText('Choose your bed')).toBeInTheDocument();
  expect(api.shops.getBedAvailability).toHaveBeenCalledWith(7, { date: '2026-12-10', startTime: '10:00', duration: '60' });
  expect(screen.getByRole('button', { name: /Bed 2/ })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: /Bed 3/ }));
  fireEvent.click(screen.getByRole('button', { name: /Bed 1/ }));
  expect(screen.getByRole('button', { name: /Bed 3/ })).toHaveAttribute('aria-pressed', 'true');
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 60 minutes, 6,000 VND' }));
  fireEvent.change(screen.getByLabelText(/Phone Number/), { target: { value: '0901234567' } });
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledTimes(1));
  expect(api.bookings.create).toHaveBeenCalledWith(expect.objectContaining({ bedIds: [3, 1] }));
});

test('does not send bedIds when no bed is chosen, and a single guest picks one bed at a time', async () => {
  (api.shops.getById as jest.Mock).mockResolvedValue({ data: { shopId: 7, shopName: 'Shinjuku Store', status: 'Open', bedCount: 3 } });
  (api.shops.getBedAvailability as jest.Mock).mockResolvedValue({ data: bedMap });
  render(<BookingForm context={{ ...context, numberOfPeople: 1 }} />);
  await screen.findByText('Choose your bed');
  fireEvent.click(screen.getByRole('button', { name: /Bed 1/ }));
  fireEvent.click(screen.getByRole('button', { name: /Bed 3/ }));
  expect(screen.getByRole('button', { name: /Bed 1/ })).toHaveAttribute('aria-pressed', 'false');
  fireEvent.click(screen.getByRole('button', { name: /Bed 3/ }));
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  await waitFor(() => expect(api.bookings.create).toHaveBeenCalledTimes(1));
  expect((api.bookings.create as jest.Mock).mock.calls[0][0]).not.toHaveProperty('bedIds');
});

test('refreshes the bed map after the chosen bed is taken', async () => {
  (api.shops.getById as jest.Mock).mockResolvedValue({ data: { shopId: 7, shopName: 'Shinjuku Store', status: 'Open', bedCount: 3 } });
  (api.shops.getBedAvailability as jest.Mock)
    .mockResolvedValueOnce({ data: bedMap })
    .mockResolvedValue({ data: bedMap.map(bed => bed.bedId === 1 ? { ...bed, isAvailable: false } : bed) });
  (api.bookings.create as jest.Mock).mockRejectedValueOnce(Object.assign(new Error('Bed taken'), { code: 'NO_BED_AVAILABLE', details: { suggestedSlots: [] } }));
  render(<BookingForm context={{ ...context, numberOfPeople: 1 }} />);
  await screen.findByText('Choose your bed');
  fireEvent.click(screen.getByRole('button', { name: /Bed 1/ }));
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByText('No beds are left at this time. Please choose another time.')).toBeInTheDocument();
  await waitFor(() => expect(screen.getByRole('button', { name: /Bed 1/ })).toBeDisabled());
  expect(screen.getByRole('button', { name: /Bed 1/ })).toHaveAttribute('aria-pressed', 'false');
});

test('explains that the branch has too few beds for the guests and blocks the booking', async () => {
  (api.shops.getById as jest.Mock).mockResolvedValue({ data: { shopId: 7, shopName: 'Shinjuku Store', status: 'Open', bedCount: 2 } });
  render(<BookingForm context={{ ...context, numberOfPeople: 5 }} />);
  const notice = await screen.findByTestId('over-capacity');
  expect(notice).toHaveTextContent('This branch has 2 beds, so at most 2 guests can be served at the same time.');
  expect(screen.getByRole('link', { name: 'Choose a time for 2 guests' })).toHaveAttribute('href', '/dashboard?shopId=7&people=2&date=2026-12-10');
  fireEvent.click(screen.getByRole('button', { name: 'Full Body Massage, 30 minutes, 3,000 VND' }));
  fireEvent.click(screen.getByRole('button', { name: 'Dry Head Spa, 30 minutes, 3,000 VND' }));
  fireEvent.change(screen.getByLabelText(/Phone Number/), { target: { value: '0901234567' } });
  expect(screen.getByRole('button', { name: 'Confirm Booking' })).toBeDisabled();
});

test('lists each guest with staff and bed, and offers to book the remaining guests', async () => {
  (api.shops.getById as jest.Mock).mockResolvedValue({ data: { shopId: 7, shopName: 'Shinjuku Store', status: 'Open', bedCount: 2 } });
  (api.bookings.create as jest.Mock).mockResolvedValue({ data: {
    bookingCode: 'BK900',
    therapistAssignments: [
      { personIndex: 2, therapistName: 'Mei', bedName: 'Bed 2' },
      { personIndex: 1, therapistName: 'Yuki', bedName: 'Bed 1' },
    ],
  } });
  render(<BookingForm context={{ ...context, remaining: 3 }} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByText('BK900')).toBeInTheDocument();
  expect(screen.getByTestId('guest-assignments').textContent).toMatch(/Guest 1.*Yuki.*Bed 1.*Guest 2.*Mei.*Bed 2/);
  const card = screen.getByTestId('remaining-guests');
  expect(card).toHaveTextContent('Book the remaining 3 guests');
  expect(card).toHaveTextContent('BK900');
  expect(screen.getByRole('link', { name: 'Choose a time for 3 guests' })).toHaveAttribute('href', '/dashboard?shopId=7&people=3&date=2026-12-10');
});

test('rejects a duplicated group staff list as incomplete booking details', async () => {
  render(<BookingForm context={{ ...context, numberOfPeople: 2, therapistIds: [4, 4] }} />);
  await screen.findByText('Shinjuku Store');
  expect(screen.getByText('Booking details are incomplete. Please select a slot again.')).toBeInTheDocument();
});

test('the booking code screen can be closed from the corner or the button', async () => {
  render(<BookingForm context={{ ...context, numberOfPeople: 1 }} />);
  await screen.findByText('Shinjuku Store');
  fillBooking();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Booking' }));
  expect(await screen.findByText('BK123')).toBeInTheDocument();
  const closers = screen.getAllByRole('link', { name: 'Close' });
  expect(closers).toHaveLength(2);
  closers.forEach(link => expect(link).toHaveAttribute('href', '/'));
});
