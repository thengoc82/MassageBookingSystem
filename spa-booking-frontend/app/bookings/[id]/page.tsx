'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { use, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, clearCustomerBookingAccess } from '@/lib/api';
import { statusBadgeClass } from '@/lib/bookingStatus';
import BookingEditForm from '@/components/booking/BookingEditForm';
import PaymentPanel from '@/components/booking/PaymentPanel';
import { cancelWarning } from '@/lib/cancellation';
import type { Booking, BookingServiceDetail } from '@/types';

// Everything except the bill is hidden when the page is printed.
const cardClass = 'rounded-3xl border border-line bg-ivory p-6 shadow-sm print:hidden';

function formatTime(t: string) {
  const [h, m] = t.split(':').map(Number);
  const ampm = h >= 12 ? 'PM' : 'AM';
  const hour = h % 12 || 12;
  return `${hour}:${String(m).padStart(2, '0')} ${ampm}`;
}

function DetailRow({ label, value }: { label: string; value: string | string[] | number | null | undefined }) {
  if (!value) return null;
  return (
    <div className="flex gap-4 py-1.5">
      <span className="w-36 shrink-0 text-sm text-ink-soft">{label}</span>
      <span className="text-sm font-medium text-espresso">{Array.isArray(value) ? value.join(', ') : value}</span>
    </div>
  );
}

function SectionHeader({ title }: { title: string }) {
  return <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-bronze">{title}</h3>;
}

export default function BookingDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { t } = useLocale();
  const { id } = use(params);
  const router = useRouter();
  const [booking, setBooking] = useState<Booking | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [notice, setNotice] = useState('');
  const customerView = typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('customer') === '1';

  async function refresh(customer = customerView) {
    try {
      const response = await api.bookings.getById(Number(id), customer);
      setBooking(response.data || response);
      setError(null);
    } catch (cause) {
      if ((cause as { status?: number })?.status === 401 && customer) {
        clearCustomerBookingAccess();
        setError('Your booking access expired. Verify your phone again to continue.');
      } else {
        setError(cause instanceof Error ? cause.message : 'Failed to load booking');
      }
    }
  }

  useEffect(() => {
    const search = new URLSearchParams(window.location.search);
    const customerView = search.get('customer') === '1';
    let active = true;
    api.bookings.getById(Number(id), customerView)
      .then(response => {
        if (!active) return;
        setBooking(response.data || response);
        setEditing(customerView && search.get('edit') === '1');
      })
      .catch(cause => {
        if (!active) return;
        if ((cause as { status?: number })?.status === 401 && customerView) {
          clearCustomerBookingAccess();
          setError('Your booking access expired. Verify your phone again to continue.');
        } else setError(cause instanceof Error ? cause.message : 'Failed to load booking');
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [id]);

  async function cancelBooking() {
    if (!booking || !confirm(cancelWarning(booking, t))) return;
    setCancelling(true);
    setNotice('');
    try {
      await api.bookings.cancel(booking.bookingId);
      setEditing(false);
      setNotice('Booking cancelled.');
      await refresh(true);
    } catch (cause) {
      const response = cause as { status?: number; code?: string; message?: string };
      if (response.status === 401) {
        clearCustomerBookingAccess();
        setError('Your booking access expired. Verify your phone again to continue.');
      } else if (response.code === 'INVALID_CANCEL_STATUS') {
        setNotice('This booking can no longer be cancelled. Its current status has been refreshed.');
        await refresh(true);
      } else {
        setNotice(response.message || 'Could not cancel this booking. Please try again.');
      }
    } finally {
      setCancelling(false);
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-cream">
        <div className="text-ink-soft">{t("Loading...")}</div>
      </div>
    );
  }

  if (error || !booking) {
    return (
      <div className="min-h-screen bg-cream py-10">
        <div className="container mx-auto max-w-2xl px-4">
          <div role="alert" className="rounded-2xl border border-booked/30 bg-booked-soft p-4 text-sm text-booked-deep">{t(error || 'Booking not found')}</div>
          <button onClick={() => customerView ? router.push('/my-bookings') : router.back()} className="mt-4 text-sm font-medium text-bronze-deep underline underline-offset-4">{t(customerView ? 'Verify phone or return to My Bookings' : 'Go back')}</button>
        </div>
      </div>
    );
  }

  const prefs = booking.preferences as Record<string, string | string[] | number | undefined> | undefined;
  const services = booking.services as BookingServiceDetail[] | undefined;
  const addons = booking.addOns as BookingServiceDetail[] | undefined;
  const assignments = booking.therapistAssignments || [];
  const singleBed = assignments.length === 1 ? assignments[0].bedName : null;

  return (
    <div className="min-h-screen bg-cream py-10">
      <div className="container mx-auto max-w-2xl space-y-5 px-4">

        <button onClick={() => customerView ? router.push('/my-bookings') : router.back()} className="flex items-center gap-1 text-sm font-medium text-bronze-deep hover:underline print:hidden">
          &larr; {t('Back')}
        </button>

        {notice && <p role="status" className="rounded-2xl bg-bronze-soft p-3 text-sm text-espresso">{t(notice)}</p>}

        {/* Header */}
        <div className={cardClass}>
          <div className="mb-4 flex items-start justify-between gap-3">
            <div>
              <h1 className="font-display text-2xl font-semibold text-espresso">{booking.bookingCode}</h1>
              <p className="mt-0.5 text-sm text-ink-soft">{booking.shopName}</p>
            </div>
            <span className={`rounded-full px-3 py-1 text-xs font-medium ${statusBadgeClass(booking.status)}`}>
              {t(booking.status)}
            </span>
          </div>
          {customerView && (booking.status === 'Booked' || booking.status === 'CONFIRMED') && <div className="flex gap-3 border-t border-line pt-4">
            <button type="button" onClick={() => { setEditing(true); setNotice(''); }} className="rounded-full bg-bronze px-5 py-2 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep">{t("Edit booking")}</button>
            <button type="button" onClick={() => void cancelBooking()} disabled={cancelling} className="rounded-full border border-booked px-5 py-2 text-sm font-semibold text-booked-deep transition-colors hover:bg-booked-soft disabled:opacity-50">{t(cancelling ? 'Cancelling...' : 'Cancel booking')}</button>
          </div>}
          {customerView && booking.status === 'PENDING_PAYMENT' && <div className="flex flex-wrap gap-3 border-t border-line pt-4">
            <button type="button" onClick={() => void cancelBooking()} disabled={cancelling} className="rounded-full border border-booked px-5 py-2 text-sm font-semibold text-booked-deep transition-colors hover:bg-booked-soft disabled:opacity-50">{t(cancelling ? 'Cancelling...' : 'Cancel booking')}</button>
          </div>}
        </div>

        {customerView && editing && (booking.status === 'Booked' || booking.status === 'CONFIRMED') && <BookingEditForm booking={booking}
          onSaved={async () => { setEditing(false); setNotice('Booking updated.'); await refresh(true); }}
          onStatusChanged={async () => { setEditing(false); setNotice('This booking can no longer be edited. Its current status has been refreshed.'); await refresh(true); }}
          onAccessExpired={() => { clearCustomerBookingAccess(); setEditing(false); setError('Your booking access expired. Verify your phone again to continue.'); }}
          onClose={() => setEditing(false)} />}

        <PaymentPanel bookingId={booking.bookingId} customerView={customerView} onChanged={() => void refresh()} />

        {/* Date & Time */}
        <div className={cardClass}>
          <SectionHeader title={t("Date & Time")} />
          <DetailRow label={t("Date")} value={booking.bookingDate} />
          <DetailRow label={t("Time")} value={`${formatTime(booking.startTime)} - ${formatTime(booking.endTime)}`} />
          <DetailRow label={t("Guests")} value={booking.numberOfPeople} />
          {booking.originalAmount != null && (
            <DetailRow label={t("Original price")} value={`${booking.originalAmount.toLocaleString()} VND`} />
          )}
          {booking.loyaltyRank && (
            <DetailRow label={t("Loyalty rank")} value={booking.loyaltyRank} />
          )}
          {booking.discountAmount != null && booking.discountAmount > 0 && (
            <DetailRow
              label={t("Member discount")}
              value={`${booking.discountPercent || 0}% (-${booking.discountAmount.toLocaleString()} VND)`}
            />
          )}
          {booking.totalAmount != null && (
            <DetailRow label={t("Final price")} value={`${booking.totalAmount.toLocaleString()} VND`} />
          )}
          {assignments.length > 1 ? (
            <div className="flex gap-4 py-1.5">
              <span className="w-36 shrink-0 text-sm text-ink-soft">{t("Therapists")}</span>
              <div className="space-y-0.5 text-sm font-medium text-espresso">
                {assignments
                  .slice().sort((a, b) => a.personIndex - b.personIndex)
                  .map(ta => (
                    <div key={ta.therapistId}>
                      {t("Person")} {ta.personIndex}: {ta.therapistName}{ta.bedName ? ` · ${ta.bedName}` : ''}
                    </div>
                  ))}
              </div>
            </div>
          ) : (
            <DetailRow label={t("Therapist")} value={booking.therapistName ? `${booking.therapistName}${singleBed ? ` · ${singleBed}` : ''}` : booking.therapistName} />
          )}
        </div>

        {/* Services */}
        {services && services.length > 0 && (
          <div className={cardClass}>
            <SectionHeader title={t("Services")} />
            <div className="space-y-1.5">
              {services.map((s, i) => (
                <div key={i} className="flex justify-between text-sm">
                  <span className="text-espresso">{s.courseName || t('Service #{id}', { id: s.courseId })}</span>
                  <span className="text-xs text-ink-soft">{t("Person")} {s.personIndex}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Addons */}
        {addons && addons.length > 0 && (
          <div className={cardClass}>
            <SectionHeader title={t("Add-ons")} />
            <div className="space-y-1.5">
              {addons.map((a, i) => (
                <div key={i} className="flex justify-between text-sm">
                  <span className="text-espresso">{a.courseName || t('Addon #{id}', { id: a.courseId })}</span>
                  <span className="text-xs text-ink-soft">{t("Person")} {a.personIndex}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Preferences */}
        {prefs && Object.keys(prefs).length > 0 && (
          <div className={cardClass}>
            <SectionHeader title={t("Preferences")} />

            {prefs.customerName && <DetailRow label={t("Customer")} value={prefs.customerName} />}
            {prefs.customerEmail && <DetailRow label={t("Email")} value={prefs.customerEmail} />}

            {prefs.bodyMassageDuration && (
              <DetailRow label={t("Body Massage")} value={`${prefs.bodyMassageDuration} ${t('min')}`} />
            )}

            {prefs.selectedAddons && Array.isArray(prefs.selectedAddons) && prefs.selectedAddons.length > 0 && (
              <DetailRow label={t("Add-ons")} value={prefs.selectedAddons.join(', ')} />
            )}

            {prefs.optionalExtras && Array.isArray(prefs.optionalExtras) && prefs.optionalExtras.length > 0 && (
              <DetailRow label={t("Extras")} value={prefs.optionalExtras.join(', ')} />
            )}

            {prefs.extraOptions && Array.isArray(prefs.extraOptions) && prefs.extraOptions.length > 0 && (
              <DetailRow label={t("Extras")} value={prefs.extraOptions.join(', ')} />
            )}

            {prefs.massageStrength && <DetailRow label={t("Strength")} value={prefs.massageStrength} />}

            {prefs.conversationPreference && <DetailRow label={t("Conversation")} value={prefs.conversationPreference} />}
            {prefs.chatPref && !prefs.conversationPreference && <DetailRow label={t("Conversation")} value={prefs.chatPref} />}

            {prefs.focusAreas && Array.isArray(prefs.focusAreas) && prefs.focusAreas.length > 0 && (
              <DetailRow label={t("Focus Areas")} value={prefs.focusAreas.join(', ')} />
            )}

            {prefs.avoidAreas && Array.isArray(prefs.avoidAreas) && prefs.avoidAreas.length > 0 && (
              <DetailRow label={t("Avoid Areas")} value={prefs.avoidAreas.join(', ')} />
            )}

            {prefs.notes && <DetailRow label={t("Notes")} value={prefs.notes} />}
          </div>
        )}

      </div>
    </div>
  );
}
