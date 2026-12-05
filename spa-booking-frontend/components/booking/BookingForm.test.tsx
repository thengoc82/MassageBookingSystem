import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import BookingForm from './BookingForm';
import { LocaleProvider } from '@/contexts/LocaleContext';
import { api, clearCustomerBookingAccess, getCustomerBookingAccess } from '@/lib/api';

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api');
  return {
    ...actual,
    api: {
      ...actual.api,
      shops: {
        ...actual.api.shops,
        getById: jest.fn(),
        getCourses: jest.fn(),
        getTherapists: jest.fn(),
        getBedAvailability: jest.fn(),
        getAvailableSlots: jest.fn(),
      },
      bookings: {
        ...actual.api.bookings,
        requestAccessCode: jest.fn(),
        verifyAccessCode: jest.fn(),
        quote: jest.fn(),
        create: jest.fn(),
      },
    },
  };
});

const futureDate = '2026-12-20';
const context = {
  shopId: 1,
  bookingDate: futureDate,
  startTime: '10:00',
  duration: 60,
  numberOfPeople: 1,
  selectedCourses: [{ courseId: 10, duration: 60, price: 500000 }],
};

describe('BookingForm phone verification and loyalty discount', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    clearCustomerBookingAccess();
    window.localStorage.setItem('massage-booking-language', 'en');
    (api.shops.getById as jest.Mock).mockResolvedValue({
      data: { shopId: 1, shopName: 'Test Spa', status: 'Open', openTime: '08:00', closeTime: '21:00', bedCount: 4 },
    });
    (api.shops.getCourses as jest.Mock).mockResolvedValue({
      data: [{
        courseId: 10,
        courseName: 'Swedish Massage',
        courseType: 'main',
        duration: 60,
        price: 500000,
        status: 'Active',
        durations: [{ duration: 60, price: 500000 }],
      }],
    });
    (api.shops.getBedAvailability as jest.Mock).mockResolvedValue({ data: [] });
    (api.shops.getAvailableSlots as jest.Mock).mockResolvedValue({
      data: [{ startTime: '10:00', endTime: '11:00', availableCapacity: 2 }],
    });
  });

  test('requires OTP verification, displays Gold loyalty quote, and resets verification on phone change', async () => {
    (api.bookings.requestAccessCode as jest.Mock).mockResolvedValue({ data: { delivery: 'terminal' } });
    (api.bookings.verifyAccessCode as jest.Mock).mockResolvedValue({ data: { accessToken: 'valid-jwt-token' } });
    (api.bookings.quote as jest.Mock).mockResolvedValue({
      data: {
        originalAmount: 500000,
        loyaltyRank: 'Gold',
        discountPercent: 10,
        discountAmount: 50000,
        finalAmount: 450000,
        currency: 'VND',
      },
    });
    (api.bookings.create as jest.Mock).mockResolvedValue({
      data: {
        bookingId: 99,
        bookingCode: 'BK999',
        status: 'CONFIRMED',
        paymentMethod: 'PAY_AT_COUNTER',
        paymentStatus: 'unpaid',
      },
    });

    render(<LocaleProvider><BookingForm context={context} /></LocaleProvider>);
    await screen.findByText('Test Spa');

    const submitButton = screen.getByRole('button', { name: 'Confirm Booking' });
    const phoneInput = screen.getByLabelText(/Phone Number/i);

    fireEvent.change(phoneInput, { target: { value: '0901234567' } });
    expect(submitButton).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Verify phone' }));
    await waitFor(() => expect(api.bookings.requestAccessCode).toHaveBeenCalledWith('0901234567'));

    const otpInput = await screen.findByLabelText('Verification code');
    fireEvent.change(otpInput, { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: 'Confirm code' }));

    await waitFor(() => expect(api.bookings.verifyAccessCode).toHaveBeenCalledWith('0901234567', '123456'));
    expect(getCustomerBookingAccess()?.phone).toBe('0901234567');

    await waitFor(() => expect(api.bookings.quote).toHaveBeenCalled());
    expect(await screen.findByText('Gold')).toBeInTheDocument();
    expect(screen.getByText(/10%/)).toBeInTheDocument();
    expect(screen.getByText(/450\.000|450,000/)).toBeInTheDocument();
    expect(submitButton).not.toBeDisabled();

    // Changing phone number invalidates verification for the new phone
    fireEvent.change(phoneInput, { target: { value: '0909998888' } });
    expect(submitButton).toBeDisabled();
    expect(screen.queryByText('Gold')).not.toBeInTheDocument();
  });
});
