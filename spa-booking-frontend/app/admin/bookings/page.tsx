'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useEffect, useMemo, useCallback } from 'react';
import { useRouter } from 'next/navigation';
import { Search } from 'lucide-react';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';
import { localDateStr } from '@/lib/dates';

type Action = 'cancel' | 'checkin' | 'checkout';

const COLUMNS = [
  { status: 'Booked', statuses: ['PENDING_PAYMENT', 'CONFIRMED', 'Booked'], title: 'Reserved', hint: 'Waiting to arrive', tint: 'bg-bronze-soft' },
  { status: 'CheckedIn', statuses: ['CHECKED_IN', 'IN_SERVICE', 'CheckedIn'], title: 'Kanban checked in', hint: 'In a session now', tint: 'bg-nobed-soft' },
  { status: 'CheckedOut', statuses: ['COMPLETED', 'NO_SHOW', 'CheckedOut'], title: 'Kanban completed', hint: 'Finished', tint: 'bg-bronze-soft' },
] as const;

const RESERVED_STATUSES = new Set(['PENDING_PAYMENT', 'CONFIRMED', 'Booked']);
const CHECKIN_ELIGIBLE_STATUSES = new Set(['CONFIRMED', 'Booked']);
const CHECKED_IN_STATUSES = new Set(['CHECKED_IN', 'IN_SERVICE', 'CheckedIn']);
const COMPLETED_STATUSES = new Set(['COMPLETED', 'CheckedOut']);

function formatMoney(amount: number, locale: string) {
  return `${amount.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US')}đ`;
}

function therapistLine(b: any): { initials: string; text: string } {
  if (Array.isArray(b.therapistAssignments) && b.therapistAssignments.length > 0) {
    const list = b.therapistAssignments
      .slice()
      .sort((a: any, c: any) => a.personIndex - c.personIndex);
    const first = list[0].therapistName as string;
    const initials = first.split(/\s+/).slice(0, 2).map(p => p[0]).join('').toUpperCase();
    return {
      initials,
      text: list.length > 1
        ? list.map((t: any) => `P${t.personIndex} ${t.therapistName}`).join(', ')
        : first,
    };
  }
  if (b.therapistName) {
    return {
      initials: b.therapistName.split(/\s+/).slice(0, 2).map((p: string) => p[0]).join('').toUpperCase(),
      text: b.therapistName,
    };
  }
  return { initials: '?', text: 'Assigned at check-in' };
}

function BookingCard({
  b,
  onAction,
  onOpen,
  onCollectCash,
}: {
  b: any;
  onAction: (id: number, a: Action) => void;
  onOpen: (id: number) => void;
  onCollectCash: (booking: any) => void;
}) {
  const { locale, t } = useLocale();
  const therapist = therapistLine(b);
  const done = COMPLETED_STATUSES.has(b.status) || b.status === 'NO_SHOW';
  const isCompleted = COMPLETED_STATUSES.has(b.status);
  const isCheckedIn = CHECKED_IN_STATUSES.has(b.status);
  const isReserved = RESERVED_STATUSES.has(b.status);
  const canCheckin = CHECKIN_ELIGIBLE_STATUSES.has(b.status);
  const amountDue = typeof b.amountDue === 'number' ? b.amountDue : (typeof b.totalAmount === 'number' ? b.totalAmount : 0);
  const isQr = b.paymentMethod === 'QR';
  const isPaid = b.paymentStatus === 'paid';
  const isUnpaid = b.paymentStatus === 'unpaid';
  const canPayAtCounter = isCompleted && !isQr && isUnpaid;

  return (
    <article
      data-testid={`kanban-card-${b.bookingId}`}
      className={`flex flex-col gap-2.5 rounded-[10px] bg-ivory ring-1 ring-line ${done ? 'p-3.5' : 'p-3.5'}`}
    >
      <div className="flex items-baseline gap-2.5">
        <button
          type="button"
          onClick={() => onOpen(b.bookingId)}
          className="font-display text-xl font-bold tracking-tight hover:underline"
        >
          {b.startTime} to {b.endTime}
        </button>
        <span className="flex-1" />
        {isCheckedIn && (
          <span className="flex items-center gap-1.5 text-[13px] font-semibold text-bronze-deep">
            <span aria-hidden="true" className="h-2 w-2 rounded-full bg-amber" />
            {t("In session")}</span>
        )}
        {b.numberOfPeople > 1 && (
          <span className="rounded-full bg-bronze-soft px-2 py-0.5 text-xs font-semibold text-bronze-deep">
            {b.numberOfPeople} {t("guests")}</span>
        )}
      </div>
      <div className="text-sm leading-snug">
        <div className="font-semibold">{b.customerName || b.phoneNumber}</div>
        <div className="text-ink-soft">#{b.bookingCode}{b.bookingDate ? `, ${b.bookingDate}` : ''}</div>
        {b.status !== 'Cancelled' && b.status !== 'CANCELLED' && b.paymentStatus && (
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs" data-testid="booking-payment">
            <span
              data-testid={`payment-badge-${b.bookingId}`}
              className={`rounded-full px-2.5 py-0.5 font-semibold ${
                isPaid ? 'bg-free-soft text-espresso' : 'bg-nobed-soft text-espresso'
              }`}
            >
              {t(({ unpaid: 'Unpaid', pending: 'Awaiting confirmation', paid: 'Paid', refunded: 'Refunded', package: 'Covered by package' } as Record<string, string>)[b.paymentStatus] || 'Unpaid')}
            </span>
            {isPaid && (
              <span className="text-ink-soft" data-testid={`payment-method-${b.bookingId}`}>
                {t(isQr ? 'QR' : 'Cash at counter method')}
              </span>
            )}
            {!isPaid && b.paymentMethod && (
              <span className="text-ink-soft" data-testid={`payment-method-${b.bookingId}`}>
                {t(isQr ? 'QR' : 'Pay at counter')}
              </span>
            )}
            {amountDue > 0 && (
              <span className="font-semibold text-espresso">
                · {formatMoney(amountDue, locale)}
              </span>
            )}
            {typeof b.discountAmount === 'number' && b.discountAmount > 0 && (
              <span className="text-xs text-bronze-deep">
                ({t('Original price')}: {formatMoney(b.originalAmount || 0, locale)} · {b.loyaltyRank || ''} -{b.discountPercent || 0}% / -{formatMoney(b.discountAmount, locale)})
              </span>
            )}
          </div>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span aria-hidden="true" className="flex h-[26px] w-[26px] shrink-0 items-center justify-center rounded-full bg-bronze-soft text-[11px] font-semibold">
          {therapist.initials}
        </span>
        <span className="min-w-0 flex-1 truncate text-[13px] text-ink-soft">{therapist.text}</span>
        {isReserved && (
          <>
            <button
              type="button"
              onClick={() => onAction(b.bookingId, 'cancel')}
              className="h-10 rounded-[10px] px-3 text-[13px] font-semibold text-booked-deep hover:bg-booked-soft"
            >
              {t("Cancel")}</button>
            {canCheckin && (
              <button
                type="button"
                onClick={() => onAction(b.bookingId, 'checkin')}
                className="h-10 rounded-[10px] bg-bronze px-4 text-[13px] font-semibold text-white hover:bg-bronze-deep"
              >
                {t("Check-in")}</button>
            )}
          </>
        )}
        {isCheckedIn && (
          <button
            type="button"
            onClick={() => onAction(b.bookingId, 'checkout')}
            className="h-10 rounded-[10px] bg-bronze px-4 text-[13px] font-semibold text-white hover:bg-bronze-deep"
          >
            {t("Complete service")}</button>
        )}
        {canPayAtCounter && (
          <button
            type="button"
            onClick={() => onCollectCash(b)}
            data-testid={`kanban-pay-btn-${b.bookingId}`}
            className="h-10 rounded-[10px] bg-espresso px-4 text-[13px] font-semibold text-white hover:bg-espresso-2"
          >
            {t("Pay at counter action")}</button>
        )}
      </div>
    </article>
  );
}

function AdminBookings() {
  const { locale, t } = useLocale();
  const router = useRouter();
  const today = localDateStr();
  const [bookings, setBookings] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [date, setDate] = useState(today); // '' means every date
  const [query, setQuery] = useState('');
  const [showCancelled, setShowCancelled] = useState(false);
  const [cashTarget, setCashTarget] = useState<any | null>(null);
  const [cashIdempotencyKey, setCashIdempotencyKey] = useState<string | undefined>(undefined);
  const [collectingCash, setCollectingCash] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params: Record<string, string> = { size: '200' };
      if (date) {
        params.dateFrom = date;
        params.dateTo = date;
      }
      const res = await api.admin.getBookings(params);
      setBookings(res.data?.data || res.data || []);
      setError('');
    } catch (e: any) {
      setError(e.message || 'Failed to load bookings');
    } finally {
      setLoading(false);
    }
  }, [date]);

  useEffect(() => { load(); }, [load]);

  const handleAction = async (id: number, action: Action) => {
    try {
      if (action === 'cancel') await api.admin.cancelBooking(id);
      if (action === 'checkin') await api.admin.checkinBooking(id);
      if (action === 'checkout') await api.admin.checkoutBooking(id);
      load();
    } catch (e: any) {
      setError(e.message || 'Action failed');
    }
  };

  const openCashDialog = (booking: any) => {
    const key = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : undefined;
    setCashIdempotencyKey(key);
    setCashTarget(booking);
  };

  const confirmCashCollection = async () => {
    if (!cashTarget || collectingCash) return;
    setCollectingCash(true);
    setError('');
    try {
      await api.admin.collectCashPayment(cashTarget.bookingId, cashIdempotencyKey);
      setCashTarget(null);
      await load();
    } catch (e: any) {
      setError(e.message || 'Payment failed. Please try again.');
    } finally {
      setCollectingCash(false);
    }
  };

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q
      ? bookings.filter(b => `${b.phoneNumber} ${b.bookingCode}`.toLowerCase().includes(q))
      : bookings;
    return list.slice().sort((a, b) => `${a.bookingDate}${a.startTime}`.localeCompare(`${b.bookingDate}${b.startTime}`));
  }, [bookings, query]);

  const cancelled = visible.filter(b => b.status === 'Cancelled');
  const active = bookings.filter(b => b.status !== 'Cancelled').length;

  const subtitle = t('{date}. {active} bookings, {cancelled} cancelled.', {
    date: date ? new Date(date + 'T00:00:00').toLocaleDateString(locale === 'vi' ? 'vi-VN' : 'en-US', { weekday: 'long', day: 'numeric', month: 'short' }) : t('All dates'),
    active,
    cancelled: bookings.length - active,
  });

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="min-w-0 flex-1 space-y-5 px-8 py-6">
        <header className="flex flex-wrap items-end gap-4">
          <div className="flex-1">
            <h1 className="text-[34px] font-bold leading-[1.1] tracking-tight">{t("Bookings")}</h1>
            <p className="mt-2 text-sm text-ink-soft">{subtitle}</p>
          </div>
          <div className="flex h-11 min-w-[240px] items-center gap-2 rounded-[10px] border border-line bg-ivory px-3.5 text-sm">
            <Search size={16} aria-hidden="true" className="text-ink-soft" />
            <label htmlFor="q" className="sr-only">{t("Search bookings")}</label>
            <input
              id="q"
              type="search"
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder={t("Find by phone or code")}
              className="w-full bg-transparent outline-none"
            />
          </div>
          <div className="flex items-center gap-1">
            <label htmlFor="date" className="sr-only">{t("Date")}</label>
            <input
              id="date"
              type="date"
              value={date}
              onChange={e => setDate(e.target.value)}
              className="h-11 rounded-[10px] border border-line bg-ivory px-3 text-sm font-medium"
            />
            <button
              type="button"
              onClick={() => setDate(date ? '' : today)}
              className="h-11 rounded-[10px] px-3 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft"
            >
              {t(date ? 'All dates' : 'Today')}
            </button>
          </div>
        </header>

        {error && <div role="alert" className="rounded-lg border border-booked/30 bg-booked-soft p-3 text-sm text-booked-deep">{t(error)}</div>}

        {loading ? (
          <div className="text-ink-soft">{t("Loading bookings…")}</div>
        ) : (
          <>
            <div className="flex flex-wrap items-start gap-5">
              {COLUMNS.map(col => {
                const cards = visible.filter(b => (col.statuses as readonly string[]).includes(b.status));
                return (
                  <section
                    key={col.status}
                    aria-label={t(col.title)}
                    className={`flex min-w-[280px] flex-[1_1_300px] flex-col gap-3 rounded-[14px] p-4 ${col.tint}`}
                  >
                    <div className="flex items-baseline gap-2.5">
                      <h2 className="text-xl font-bold">{t(col.title)}</h2>
                      <span className="text-sm font-semibold text-ink-soft">{cards.length}</span>
                      <span className="flex-1" />
                      <span className="text-[13px] text-ink-soft">{t(col.hint)}</span>
                    </div>
                    {cards.length === 0 ? (
                      <p className="py-6 text-center text-sm text-ink-soft">{t("Nothing here.")}</p>
                    ) : (
                      cards.map(b => (
                        <BookingCard
                          key={b.bookingId}
                          b={b}
                          onAction={handleAction}
                          onOpen={id => router.push(`/bookings/${id}`)}
                          onCollectCash={openCashDialog}
                        />
                      ))
                    )}
                  </section>
                );
              })}
            </div>

            {cancelled.length > 0 && (
              <div>
                <button
                  type="button"
                  aria-expanded={showCancelled}
                  onClick={() => setShowCancelled(v => !v)}
                  className="h-11 rounded-[10px] px-3 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft"
                >
                  {t(showCancelled ? 'Hide' : 'Show')} {cancelled.length} {t("cancelled")}</button>
                {showCancelled && (
                  <ul className="mt-2 divide-y divide-line rounded-[10px] bg-ivory ring-1 ring-line">
                    {cancelled.map(b => (
                      <li key={b.bookingId} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm text-ink-soft">
                        <span className="font-semibold text-espresso">{b.startTime} to {b.endTime}</span>
                        <span>{b.phoneNumber}</span>
                        <span>#{b.bookingCode}</span>
                        <button
                          type="button"
                          onClick={() => router.push(`/bookings/${b.bookingId}`)}
                          className="ml-auto font-semibold text-bronze-deep hover:underline"
                        >
                          {t("View details")}</button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </>
        )}

        {cashTarget && (
          <div role="dialog" aria-modal="true" aria-labelledby="kanban-cash-dialog-title" className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/40 p-4">
            <div className="w-full max-w-md rounded-2xl border border-line bg-ivory p-6 shadow-xl">
              <h2 id="kanban-cash-dialog-title" className="font-display text-xl font-bold text-espresso">
                {t('Confirm cash payment')}
              </h2>
              <dl className="mt-4 space-y-2 rounded-xl bg-cream p-4 text-sm">
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-soft">{t('Booking ID')}</dt>
                  <dd className="font-semibold text-espresso">#{cashTarget.bookingCode} (ID: {cashTarget.bookingId})</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-soft">{t('Customer')}</dt>
                  <dd className="font-semibold text-espresso">{cashTarget.customerName || cashTarget.phoneNumber}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-soft">{t('Branch')}</dt>
                  <dd className="font-semibold text-espresso">{cashTarget.shopName || `#${cashTarget.shopId}`}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-soft">{t('Services')}</dt>
                  <dd className="text-right font-semibold text-espresso">
                    {[...(cashTarget.services || []), ...(cashTarget.addOns || [])]
                      .map((s: any) => s.courseName)
                      .filter(Boolean)
                      .join(', ') || t('None')}
                  </dd>
                </div>
                <div className="flex justify-between gap-2 border-t border-line pt-2">
                  <dt className="text-ink-soft">{t('Amount due')}</dt>
                  <dd className="font-bold text-espresso">
                    {formatMoney(
                      typeof cashTarget.amountDue === 'number'
                        ? cashTarget.amountDue
                        : (cashTarget.totalAmount || 0),
                      locale,
                    )}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-soft">{t('Payment method')}</dt>
                  <dd className="font-semibold text-espresso">{t('Cash at counter method')}</dd>
                </div>
              </dl>
              <div className="mt-5 flex justify-end gap-3">
                <button
                  type="button"
                  disabled={collectingCash}
                  onClick={() => setCashTarget(null)}
                  className="rounded-full border border-line px-4 py-2 text-sm font-semibold text-espresso hover:bg-cream disabled:opacity-50"
                >
                  {t('Cancel')}
                </button>
                <button
                  type="button"
                  disabled={collectingCash}
                  onClick={() => void confirmCashCollection()}
                  data-testid="kanban-confirm-cash-btn"
                  className="rounded-full bg-bronze px-5 py-2 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50"
                >
                  {t(collectingCash ? 'Working...' : 'Confirm money received')}
                </button>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

export default function Page() {
  return (
    <RequireAuth allowedRoles={['admin']}>
      <AdminBookings />
    </RequireAuth>
  );
}
