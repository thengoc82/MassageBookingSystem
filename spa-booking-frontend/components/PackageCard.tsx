'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import { formatVnd } from '@/lib/money';
import { formatLocalDate, localDateStr } from '@/lib/dates';
import type { MembershipPackage } from '@/types';

const STATUS_LABEL = {
  pending: 'Awaiting payment', active: 'Active', cancelled: 'Cancelled', completed: 'Completed', expired: 'Expired',
} as const;
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'] as const;
const METHOD_LABEL: Record<string, string> = { cash: 'Cash at the counter', qr: 'Scan QR code' };
const field = 'rounded-xl border border-line bg-white px-3 py-2 text-espresso';
const button = 'rounded-full border border-bronze px-4 py-2 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft disabled:opacity-50';

type Panel = null | 'hold' | 'transfer' | 'ticket' | 'visits' | 'makeup';

/** One package with its balances and the things a customer can do with it. */
export default function PackageCard({ pkg, onChanged }: { pkg: MembershipPackage; onChanged: () => void }) {
  const { locale, t } = useLocale();
  const [panel, setPanel] = useState<Panel>(null);
  const [detail, setDetail] = useState<MembershipPackage | null>(null);
  const [fromDate, setFromDate] = useState('');
  const [days, setDays] = useState(7);
  const [toPhone, setToPhone] = useState('');
  const [ticketDate, setTicketDate] = useState('');
  const [ticketTime, setTicketTime] = useState(pkg.slotTime);
  const [makeupDate, setMakeupDate] = useState('');
  const [makeupTime, setMakeupTime] = useState(pkg.slotTime);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const money = (amount: number) => formatVnd(amount, locale);
  const active = pkg.status === 'active';
  const isWeekly = pkg.packageType === 'weekly';
  const waiting = pkg.status === 'pending' && pkg.paymentMethod === 'qr';
  useEffect(() => {
    if (!waiting) return;
    const id = setInterval(onChanged, 5000);
    return () => clearInterval(id);
  }, [waiting, onChanged]);
  const wasWaiting = useRef(false);
  const [justActivated, setJustActivated] = useState(false);
  useEffect(() => {
    if (wasWaiting.current && active) setJustActivated(true);
    wasWaiting.current = waiting;
  }, [waiting, active]);
  const [tomorrow] = useState(() => localDateStr(new Date(Date.now() + 86400000)));

  async function run(action: 'hold' | 'cancel' | 'transfer' | 'tickets' | 'sync' | 'makeup', body: Record<string, unknown>, done: string) {
    setBusy(true); setError(''); setMessage('');
    try {
      const response = await api.packages.action(pkg.packageId, action, body);
      const data = response.data?.package || response.data;
      setDetail(data);
      setMessage(done);
      setPanel(null);
      onChanged();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Something went wrong. Please try again.');
    } finally { setBusy(false); }
  }

  async function showVisits() {
    setPanel(panel === 'visits' ? null : 'visits');
    if (!detail?.bookings) {
      try { setDetail((await api.packages.get(pkg.packageId)).data); } catch { /* the list still works without it */ }
    }
  }

  async function cancelVisit(bookingId: number) {
    if (!window.confirm(t('Cancel this appointment?'))) return;
    setBusy(true); setError(''); setMessage('');
    try {
      await api.bookings.cancel(bookingId);
      setDetail((await api.packages.get(pkg.packageId)).data);
      setMessage('Appointment cancelled.');
      onChanged();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not cancel appointment.');
    } finally { setBusy(false); }
  }

  function cancel() {
    const refund = pkg.paid ? money(pkg.refundIfCancelledNow ?? 0) : null;
    const text = refund
      ? t('Cancel this package? You will be refunded {amount} (what you paid minus the days already used).', { amount: refund })
      : t('Cancel this package?');
    if (window.confirm(text)) void run('cancel', {}, 'Package cancelled.');
  }

  const view = detail || pkg;
  const visits = view.bookings || [];

  return (
    <article className="rounded-3xl border border-line bg-ivory p-6 shadow-sm" data-testid="package-card">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-display text-xl font-semibold text-espresso">
            {isWeekly ? (pkg.planName || t('Weekly Recurring Package')) : t('{days}-day package', { days: pkg.planDays })} · {pkg.code}
          </h3>
          <p className="mt-1 text-sm text-ink-soft">
            {pkg.shopName ? `${pkg.shopName} · ` : ''}{pkg.courseName} ·{' '}
            {isWeekly && pkg.fixedWeekday != null
              ? t('Every {weekday} at {time}', { weekday: t(WEEKDAYS[pkg.fixedWeekday]), time: pkg.slotTime })
              : t('every day at {time}', { time: pkg.slotTime })} · {formatLocalDate(pkg.startDate, locale)} → {formatLocalDate(view.endDate, locale)}
          </p>
        </div>
        <span className="rounded-full bg-bronze-soft px-3 py-1 text-xs font-medium text-espresso" data-testid="package-status">{t(STATUS_LABEL[pkg.status])}</span>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <div className="rounded-xl bg-cream px-3 py-2"><dt className="text-xs text-ink-soft">{t(isWeekly ? 'Remaining sessions' : 'Days left')}</dt><dd className="font-semibold text-espresso" data-testid="days-left">{view.remainingDays}{isWeekly && view.totalSessions ? `/${view.totalSessions}` : ''}</dd></div>
        {isWeekly ? (
          <div className="rounded-xl bg-cream px-3 py-2"><dt className="text-xs text-ink-soft">{t('Makeup credits')}</dt><dd className="font-semibold text-espresso" data-testid="makeup-credits">{view.makeupCredits ?? 0}/{view.maxMakeupSessions ?? 0}</dd></div>
        ) : (
          <div className="rounded-xl bg-cream px-3 py-2"><dt className="text-xs text-ink-soft">{t('Bonus tickets left')}</dt><dd className="font-semibold text-espresso" data-testid="tickets-left">{view.bonusTicketsLeft}/{view.bonusTicketsTotal}</dd></div>
        )}
        <div className="rounded-xl bg-cream px-3 py-2"><dt className="text-xs text-ink-soft">{t('Payment')}</dt><dd className="font-semibold text-espresso">{t(view.paid ? 'PAID' : 'UNPAID')}</dd></div>
        <div className="rounded-xl bg-cream px-3 py-2"><dt className="text-xs text-ink-soft">{t('Price')}</dt><dd className="font-semibold text-espresso">{money(pkg.price)}</dd></div>
      </dl>

      {justActivated && active && <p role="status" data-testid="package-success" className="mt-4 rounded-2xl bg-free-soft p-3 text-sm font-semibold text-espresso">{t('Payment received. Your package is now active.')}</p>}
      {pkg.status === 'pending' && <div className="mt-4 rounded-2xl border border-line bg-white p-4 text-sm" data-testid="package-payment">
        <p className="font-semibold text-espresso">{t(pkg.paymentMethod ? METHOD_LABEL[pkg.paymentMethod] : 'Cash at the counter')} · {t('UNPAID')}</p>
        {pkg.paymentMethod === 'qr' ? (
          <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
            <p className="text-ink-soft">{t('Your package starts once simulated QR payment is completed.')}</p>
            <Link href={`/packages/${pkg.packageId}/pay`} className="rounded-full bg-bronze px-4 py-2 text-xs font-semibold text-white hover:bg-bronze-deep">
              {t('Complete simulated payment')}
            </Link>
          </div>
        ) : (
          <p className="mt-1 text-ink-soft">{t('Pay {amount} at the counter. Your package starts once staff confirm the payment.', { amount: money(pkg.price) })}</p>
        )}
      </div>}

      {pkg.status === 'cancelled' && pkg.refundAmount != null && <p className="mt-4 rounded-2xl bg-bronze-soft p-3 text-sm text-espresso">{t('Refund: {amount}. It is returned to your original payment method within 7–15 working days.', { amount: money(pkg.refundAmount) })}</p>}

      {(pkg.status === 'pending' || active) && <div className="mt-4 flex flex-wrap gap-2">
        {active && !isWeekly && <button type="button" className={button} onClick={() => setPanel(panel === 'hold' ? null : 'hold')}>{t('Hold package')}</button>}
        {active && !isWeekly && <button type="button" className={button} disabled={view.bonusTicketsLeft <= 0} onClick={() => setPanel(panel === 'ticket' ? null : 'ticket')}>{t('Use a bonus ticket')}</button>}
        {active && isWeekly && view.allowMakeup && (view.makeupCredits ?? 0) > 0 && (
          <button type="button" className={button} onClick={() => setPanel(panel === 'makeup' ? null : 'makeup')}>{t('Book makeup session')}</button>
        )}
        {active && pkg.canTransfer && <button type="button" className={button} onClick={() => setPanel(panel === 'transfer' ? null : 'transfer')}>{t('Transfer')}</button>}
        {active && <button type="button" className={button} onClick={() => void showVisits()}>{t('Visits')}</button>}
        {active && !isWeekly && <button type="button" className={button} disabled={busy} onClick={() => void run('sync', {}, 'Upcoming days are up to date.')}>{t('Refresh schedule')}</button>}
        <button type="button" className="rounded-full border border-booked px-4 py-2 text-sm font-semibold text-booked-deep hover:bg-booked-soft disabled:opacity-50" disabled={busy} onClick={cancel}>{t('Cancel package')}</button>
      </div>}

      {panel === 'hold' && <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={event => { event.preventDefault(); void run('hold', { fromDate, days }, 'Package held.'); }}>
        <label className="text-sm">{t('From')}<input className={`${field} ml-2`} type="date" min={tomorrow} value={fromDate} onChange={e => setFromDate(e.target.value)} required /></label>
        <label className="text-sm">{t('Days')}<input className={`${field} ml-2 w-24`} type="number" min={1} max={view.holdDaysLeft} value={days} onChange={e => setDays(Number(e.target.value))} required /></label>
        <button type="submit" className={button} disabled={busy}>{t('Hold package')}</button>
      </form>}
      {panel === 'transfer' && <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={event => { event.preventDefault(); if (window.confirm(t('A package can be transferred only once. Continue?'))) void run('transfer', { toPhone }, 'Package transferred.'); }}>
        <label className="text-sm">{t('New owner phone number')}<input className={`${field} ml-2`} inputMode="tel" value={toPhone} onChange={e => setToPhone(e.target.value)} required /></label>
        <button type="submit" className={button} disabled={busy}>{t('Transfer')}</button>
      </form>}
      {panel === 'ticket' && <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={event => { event.preventDefault(); void run('tickets', { bookingDate: ticketDate, startTime: ticketTime }, 'Bonus ticket booked.'); }}>
        <label className="text-sm">{t('Date')}<input className={`${field} ml-2`} type="date" min={tomorrow} max={view.endDate} value={ticketDate} onChange={e => setTicketDate(e.target.value)} required /></label>
        <label className="text-sm">{t('Time')}<input className={`${field} ml-2`} type="time" value={ticketTime} onChange={e => setTicketTime(e.target.value)} required /></label>
        <button type="submit" className={button} disabled={busy}>{t('Book with ticket')}</button>
      </form>}
      {panel === 'makeup' && <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={event => { event.preventDefault(); void run('makeup', { bookingDate: makeupDate, startTime: makeupTime }, 'Makeup session booked.'); }}>
        <label className="text-sm">{t('Date')}<input className={`${field} ml-2`} type="date" min={tomorrow} max={view.expireUnusedSessions ? view.endDate : undefined} value={makeupDate} onChange={e => setMakeupDate(e.target.value)} required /></label>
        <label className="text-sm">{t('Time')}<input className={`${field} ml-2`} type="time" value={makeupTime} onChange={e => setMakeupTime(e.target.value)} required /></label>
        <button type="submit" className={button} disabled={busy}>{t('Book makeup session')}</button>
      </form>}
      {panel === 'visits' && <ul className="mt-4 max-h-64 space-y-1 overflow-auto text-sm" data-testid="package-visits">
        {visits.length === 0 && <li className="text-ink-soft">{t('No visits booked yet.')}</li>}
        {visits.map(visit => <li key={visit.bookingId} className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-cream px-3 py-1.5">
          <span>
            {formatLocalDate(visit.bookingDate, locale)} · {visit.startTime}
            {visit.therapistName ? ` · ${visit.therapistName}` : ''}
            {visit.kind === 'ticket' ? ` · ${t('Bonus ticket')}` : visit.kind === 'makeup' ? ` · ${t('Makeup session')}` : ''}
          </span>
          <span className="flex items-center gap-2 text-ink-soft">
            <span>{t(visit.status)}{visit.lateCancel ? ` · ${t('Late cancel')}` : ''}</span>
            {visit.canCancel && <button type="button" disabled={busy} onClick={() => void cancelVisit(visit.bookingId)} className="text-xs font-semibold text-booked-deep underline">{t('Cancel')}</button>}
          </span>
        </li>)}
      </ul>}

      {message && <p role="status" className="mt-3 text-sm text-espresso">{t(message)}</p>}
      {error && <p role="alert" className="mt-3 text-sm text-booked-deep">{t(error)}</p>}
    </article>
  );
}
