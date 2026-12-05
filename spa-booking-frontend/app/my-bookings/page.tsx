'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, clearCustomerBookingAccess, getCustomerBookingAccess, saveCustomerBookingAccess } from '@/lib/api';
import { statusBadgeClass } from '@/lib/bookingStatus';
import LoyaltyCard from '@/components/LoyaltyCard';
import LinkedPhones from '@/components/LinkedPhones';
import MyPackages from '@/components/MyPackages';
import { cancelWarning } from '@/lib/cancellation';
import { formatVietnamDateTime } from '@/lib/dates';
import { normalizePhone, validatePhone, type FieldError } from '@/lib/validation';
import type { Booking } from '@/types';

const PAYMENT_STATUS_LABEL = {
  unpaid: 'Unpaid', pending: 'Awaiting confirmation', paid: 'Paid', refunded: 'Refunded', package: 'Covered by package',
} as const;

const PAYMENT_METHOD_LABEL = {
  QR: 'Scan QR code',
  PAY_AT_COUNTER: 'Pay at counter',
} as const;

const inputClass ='rounded-xl border border-line bg-white px-4 py-3 text-espresso placeholder:text-ink-soft/60';

function InfoCell({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-xl bg-cream px-4 py-2.5">
      <div className="text-xs font-medium uppercase tracking-wider text-ink-soft">{label}</div>
      <div className="mt-0.5 font-medium text-espresso">{value}</div>
    </div>
  );
}

function therapistLabel(booking: Booking): string | null {
  if (!booking.therapistName) return null;
  const beds = (booking.therapistAssignments || []).map(a => a.bedName).filter(Boolean) as string[];
  return beds.length ? `${booking.therapistName} · ${beds.join(', ')}` : booking.therapistName;
}

export default function MyBookingsPage() {
  const { t } = useLocale();
  const router = useRouter();
  const [phoneNumber, setPhoneNumber] = useState('');
  const [phoneError, setPhoneError] = useState<FieldError | null>(null);
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [total, setTotal] = useState(0);
  const [code, setCode] = useState('');
  const [codeSent, setCodeSent] = useState(false);
  const [codeDelivery, setCodeDelivery] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [cancellingId, setCancellingId] = useState<number | null>(null);

  const handleAccess = async () => {
    if (!phoneNumber) return;
    const invalid = validatePhone(phoneNumber);
    setPhoneError(invalid);
    if (invalid) return;
    // Spaces, dashes and +84 are accepted in the field; the API gets the plain 0-prefixed number.
    const phone = normalizePhone(phoneNumber);
    if (phone !== phoneNumber) setPhoneNumber(phone);
    setError('');
    setLoading(true);
    try {
      if (codeSent) {
        const response = await api.bookings.verifyAccessCode(phone, code);
        saveCustomerBookingAccess(phone, response.data.accessToken);
        setCodeSent(false);
        setCodeDelivery(null);
        setCode('');
        await handleSearch(1, phone);
      } else if (getCustomerBookingAccess()?.phone === phone) {
        await handleSearch(1, phone);
      } else {
        const response = await api.bookings.requestAccessCode(phone);
        setCodeDelivery(response.data?.delivery || null);
        setCodeSent(true);
      }
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Could not verify this phone number');
    } finally {
      setLoading(false);
    }
  };

  const handleResend = async () => {
    setError('');
    setLoading(true);
    try {
      const response = await api.bookings.requestAccessCode(phoneNumber);
      setCodeDelivery(response.data?.delivery || null);
      setCode('');
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : 'Could not resend the code');
    } finally {
      setLoading(false);
    }
  };

  const handleSearch = async (targetPage = 1, lookupPhone = phoneNumber) => {
    if (!lookupPhone || getCustomerBookingAccess()?.phone !== lookupPhone) return;

    try {
      setLoading(true);
      setPage(targetPage);
      setError('');
      const response = await api.bookings.getAll({ phone: lookupPhone, page: targetPage, size: 10 });

      if (response.success) {
        const pagination = response.data.pagination;
        setBookings(response.data.data || response.data);
        setTotalPages(pagination?.totalPages || 1);
        setTotal(pagination?.total || 0);
        setSearched(true);
      }
    } catch (error: unknown) {
      if ((error as { status?: number })?.status === 401) {
        clearCustomerBookingAccess();
        setBookings([]);
        setSearched(false);
        setError('Your booking access expired. Get another code to continue.');
      } else setError(error instanceof Error ? error.message : 'Failed to load bookings');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const access = getCustomerBookingAccess();
    if (access) {
      void handleSearch(1, access.phone).then(() => setPhoneNumber(access.phone));
    }
    // Restore only the token already verified in this browser tab.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleCancel = async (bookingId: number) => {
    if (!confirm(cancelWarning(bookings.find(item => item.bookingId === bookingId), t))) return;

    setCancellingId(bookingId);
    setNotice('');
    setError('');
    try {
      const response = await api.bookings.cancel(bookingId);
      if (response.success) {
        setNotice('Booking cancelled.');
        await handleSearch(page);
      }
    } catch (cause: unknown) {
      const response = cause as { status?: number; code?: string; message?: string };
      if (response.status === 401) {
        clearCustomerBookingAccess();
        setBookings([]);
        setSearched(false);
        setError('Your booking access expired. Get another code to continue.');
      } else if (response.code === 'INVALID_CANCEL_STATUS') {
        setNotice('This booking can no longer be cancelled. Its current status has been refreshed.');
        await handleSearch(page);
      } else setError(response.message || 'Failed to cancel booking');
    } finally {
      setCancellingId(null);
    }
  };

  return (
    <div className="min-h-screen bg-cream py-10 sm:py-14">
      <div className="container mx-auto max-w-4xl px-4">
        <h1 className="mb-8 font-display text-4xl font-semibold text-espresso">{t("My Bookings")}</h1>

        <form onSubmit={(e) => { e.preventDefault(); void handleAccess(); }} className="mb-8 rounded-3xl border border-line bg-ivory p-6 shadow-sm sm:p-8">
          <label htmlFor="my-bookings-phone" className="mb-2 block text-sm font-medium text-espresso">{t("Enter Your Phone Number")}</label>
          <div className="flex flex-col gap-3 sm:flex-row">
            <input
              id="my-bookings-phone"
              type="tel"
              value={phoneNumber}
              onChange={(e) => { setPhoneNumber(e.target.value); setPhoneError(null); setCodeSent(false); setCodeDelivery(null); setSearched(false); setBookings([]); setError(''); setNotice(''); }}
              placeholder="0123456789"
              aria-invalid={!!phoneError}
              aria-describedby={phoneError ? 'my-bookings-phone-error' : undefined}
              className={`flex-1 ${inputClass} ${phoneError ? 'border-booked' : ''}`}
            />
            <button
              type="submit"
              disabled={!phoneNumber || loading || (codeSent && code.length !== 6)}
              className="rounded-full bg-bronze px-7 py-3 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep disabled:bg-off disabled:text-ink-soft"
            >
              {t(loading ? 'Please wait...' : codeSent ? 'Verify and search' : getCustomerBookingAccess()?.phone === phoneNumber ? 'Search' : 'Get code')}
            </button>
          </div>
          {phoneError && <p id="my-bookings-phone-error" role="alert" className="mt-2 text-sm text-booked-deep">{t(phoneError.key, phoneError.values)}</p>}
          {codeSent && <div className="mt-5">
            <label htmlFor="my-bookings-code" className="mb-2 block text-sm font-medium text-espresso">{t("Verification code")}</label>
            <input id="my-bookings-code" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={e => setCode(e.target.value)} maxLength={6} className={inputClass} />
            <button type="button" onClick={handleResend} disabled={loading} className="ml-3 text-sm font-medium text-bronze-deep underline underline-offset-4 disabled:opacity-50">{t("Get another code")}</button>
            {codeDelivery === 'terminal' && <p className="mt-2 text-sm text-ink-soft">{t("For local development, find the code in the Flask API terminal.")}</p>}
          </div>}
          {error && <p role="alert" className="mt-3 text-sm text-booked-deep">{t(error)}</p>}
          {notice && <p role="status" className="mt-3 text-sm text-bronze-deep">{t(notice)}</p>}
        </form>

        {searched && getCustomerBookingAccess()?.phone === phoneNumber && <LoyaltyCard phone={phoneNumber} />}
        {searched && getCustomerBookingAccess()?.phone === phoneNumber && <LinkedPhones phone={phoneNumber} onLinked={() => void handleSearch(1, phoneNumber)} />}

        {searched && getCustomerBookingAccess()?.phone === phoneNumber && <MyPackages phone={phoneNumber} />}

        {searched && bookings.length === 0 && (
          <div className="rounded-3xl border border-line bg-ivory p-8 text-center text-ink-soft">
            {t("No bookings found for this phone number")}</div>
        )}

        <div className="space-y-5">
          {bookings.map((booking) => {
            const therapist = therapistLabel(booking);
            const createdAtLabel = formatVietnamDateTime(booking.booking_created_at);
            return (
              <div
                key={booking.bookingId}
                onClick={() => router.push(`/bookings/${booking.bookingId}?customer=1`)}
                className="cursor-pointer rounded-3xl border border-line bg-ivory p-6 shadow-sm transition-shadow hover:shadow-md"
              >
                <div className="mb-4 flex items-start justify-between gap-3">
                  <div>
                    <h2 className="font-display text-xl font-semibold text-espresso">{t("Booking #")} {booking.bookingCode}</h2>
                    <p className="text-ink-soft">{booking.shopName}</p>
                  </div>
                  <div className="flex flex-col items-end gap-1.5">
                    <span className={`rounded-full px-3 py-1 text-xs font-medium ${statusBadgeClass(booking.status)}`}>
                      {t(booking.status)}
                    </span>
                    {booking.status !== 'Cancelled' && booking.status !== 'CANCELLED' && booking.paymentStatus && (
                      <div className="flex flex-wrap items-center justify-end gap-1.5">
                        {booking.paymentMethod && (
                          <span className="rounded-full bg-cream px-3 py-1 text-xs font-medium text-ink-soft" data-testid="booking-payment-method">
                            {t(PAYMENT_METHOD_LABEL[booking.paymentMethod])}
                          </span>
                        )}
                        <span className="rounded-full bg-cream px-3 py-1 text-xs font-medium text-espresso" data-testid="booking-payment-status">
                          {t(PAYMENT_STATUS_LABEL[booking.paymentStatus])}
                        </span>
                      </div>
                    )}
                  </div>
                </div>

                <div className="mb-4 grid gap-3 sm:grid-cols-2">
                  <InfoCell label={t("Date")} value={booking.bookingDate} />
                  <InfoCell label={t("Time")} value={booking.startTime} />
                  <InfoCell label={t("Guests")} value={booking.numberOfPeople} />
                  {therapist && <InfoCell label={t("Therapist")} value={therapist} />}
                  {createdAtLabel && <InfoCell label={t("Booked at")} value={createdAtLabel} />}
                </div>

                {(booking.status === 'Booked' || booking.status === 'CONFIRMED') && (
                  <div className="flex gap-3">
                    <button type="button" onClick={(e) => { e.stopPropagation(); router.push(`/bookings/${booking.bookingId}?customer=1&edit=1`); }} className="flex-1 rounded-full bg-bronze py-2.5 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep">{t("Edit booking")}</button>
                    <button type="button" onClick={(e) => { e.stopPropagation(); void handleCancel(booking.bookingId); }} disabled={cancellingId === booking.bookingId}
                      className="flex-1 rounded-full border border-booked py-2.5 text-sm font-semibold text-booked-deep transition-colors hover:bg-booked-soft disabled:opacity-50">
                      {t(cancellingId === booking.bookingId ? 'Cancelling...' : 'Cancel booking')}
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {searched && totalPages > 1 && (
          <div className="mt-6 flex items-center justify-between border-t border-line pt-4">
            <span className="text-sm text-ink-soft">{total} {t(total !== 1 ? 'bookings' : 'booking')}</span>
            <div className="flex items-center gap-2">
              <button
                onClick={() => handleSearch(page - 1)}
                disabled={page <= 1 || loading}
                className="rounded-full border border-line px-4 py-1.5 text-sm text-espresso hover:bg-bronze-soft disabled:cursor-not-allowed disabled:opacity-30"
              >
                {t("Previous")}</button>
              <span className="text-sm text-ink-soft">{t("Page")}{page} of {totalPages}</span>
              <button
                onClick={() => handleSearch(page + 1)}
                disabled={page >= totalPages || loading}
                className="rounded-full border border-line px-4 py-1.5 text-sm text-espresso hover:bg-bronze-soft disabled:cursor-not-allowed disabled:opacity-30"
              >
                {t("Next")}</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
