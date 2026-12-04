'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import { statusBadgeClass } from '@/lib/bookingStatus';
import SimulatedQrCode from './SimulatedQrCode';
import type { PaymentInvoice } from '@/types';

type Props = {
  bookingId: number;
  initialInvoice?: PaymentInvoice | null;
};

function formatCurrency(amount: number, locale: 'vi' | 'en', currency = 'VND') {
  return `${amount.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US')} ${currency}`;
}

function formatCountdown(ms: number) {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

export default function InvoicePaymentView({ bookingId, initialInvoice = null }: Props) {
  const { locale, t } = useLocale();
  const [invoice, setInvoice] = useState<PaymentInvoice | null>(initialInvoice);
  const [loading, setLoading] = useState(!initialInvoice);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [qrImgFailed, setQrImgFailed] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const loadInvoice = useCallback(async () => {
    try {
      const response = await api.bookings.getPayment(bookingId);
      setInvoice(response.data || response);
      setError('');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load invoice.');
    } finally {
      setLoading(false);
    }
  }, [bookingId]);

  useEffect(() => {
    if (initialInvoice) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) void loadInvoice();
    });
    return () => { active = false; };
  }, [initialInvoice, loadInvoice]);

  const expiresAt = invoice?.hold?.expiresAt || invoice?.payment?.expiresAt;
  const bookingStatus = invoice?.booking.status;
  const paymentStatus = invoice?.payment?.status;
  const remainingMs = expiresAt && bookingStatus === 'PENDING_PAYMENT'
    ? Math.max(0, new Date(expiresAt).getTime() - nowMs)
    : null;

  useEffect(() => {
    if (!expiresAt || bookingStatus !== 'PENDING_PAYMENT') return;
    const timer = setInterval(() => {
      const current = Date.now();
      setNowMs(current);
      if (new Date(expiresAt).getTime() - current <= 0) {
        void loadInvoice();
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [expiresAt, bookingStatus, loadInvoice]);

  const waitingForSepay = Boolean(
    invoice?.bank && bookingStatus === 'PENDING_PAYMENT' && paymentStatus === 'PENDING'
  );
  useEffect(() => {
    if (!waitingForSepay) return;
    const poll = setInterval(() => {
      void loadInvoice();
    }, 4000);
    return () => clearInterval(poll);
  }, [waitingForSepay, loadInvoice]);

  async function handleSimulate(outcome: 'success' | 'failure') {
    if (!invoice || submitting) return;
    setSubmitting(true);
    setError('');
    try {
      const idempotencyKey = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : undefined;
      const response = await api.bookings.simulatePayment(bookingId, {
        outcome,
        amount: invoice.booking.totalAmount ?? invoice.payment?.amount,
        transactionRef: invoice.payment?.transactionRef,
        idempotencyKey,
        failureReason: outcome === 'failure' ? 'Simulated payment declined' : undefined,
      });
      setInvoice(response.data || response);
      if (outcome === 'success') window.dispatchEvent(new Event('loyalty:refresh'));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Payment simulation failed.');
      await loadInvoice();
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRetry() {
    if (submitting) return;
    setSubmitting(true);
    setError('');
    try {
      const response = await api.bookings.createPaymentAttempt(bookingId);
      setInvoice(response.data || response);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not start a new payment attempt.');
      await loadInvoice();
    } finally {
      setSubmitting(false);
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <p className="text-sm text-ink-soft">{t('Loading invoice...')}</p>
      </div>
    );
  }

  if (!invoice) {
    return (
      <div className="mx-auto max-w-xl rounded-2xl border border-booked/30 bg-booked-soft p-6 text-center">
        <h1 className="text-xl font-bold text-booked-deep">{t('Invoice unavailable')}</h1>
        <p className="mt-2 text-sm text-espresso">{t(error || 'This appointment is unavailable or unauthorized.')}</p>
        <Link href="/dashboard" className="mt-4 inline-flex rounded-xl bg-espresso px-5 py-2.5 text-sm font-semibold text-white hover:bg-espresso-2">
          {t('Choose another available time')}
        </Link>
      </div>
    );
  }

  const { booking, hold, payment, paymentHistory } = invoice;
  const totalAmount = booking.totalAmount ?? payment?.amount ?? 0;
  const currency = booking.currency || payment?.currency || 'VND';
  const duration = booking.itemizedCourses?.reduce((sum, item) => sum + item.duration, 0) ?? 0;
  const mainCourses = (booking.itemizedCourses || []).filter(item => item.courseType === 'main');
  const addonCourses = (booking.itemizedCourses || []).filter(item => item.courseType === 'addon');
  const isConfirmed = booking.status === 'CONFIRMED' || booking.status === 'Booked' || payment?.status === 'PAID';
  const isExpired = booking.status === 'EXPIRED' || hold?.status === 'EXPIRED' || payment?.status === 'EXPIRED';
  const isCancelled = booking.status === 'CANCELLED' || booking.status === 'Cancelled';
  const isFailed = booking.status === 'PENDING_PAYMENT' && paymentStatus === 'FAILED';
  const isPending = booking.status === 'PENDING_PAYMENT' && paymentStatus === 'PENDING' && !isExpired;

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div className="rounded-2xl border border-line bg-ivory p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-bronze">
              {invoice.simulated ? t('Simulated Payment Invoice') : (invoice.paymentEnvironment === 'test' ? 'SePay Test Mode' : t('Payment'))}
            </p>
            <h1 className="mt-1 font-display text-2xl font-bold text-espresso">{booking.bookingCode}</h1>
            <p className="text-sm text-ink-soft">{booking.shopName}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <span className={`rounded-full px-3 py-1 text-xs font-semibold ${statusBadgeClass(booking.status)}`}>
              {t('Booking')}: {t(booking.status)}
            </span>
            {payment && (
              <span className="rounded-full bg-cream px-3 py-1 text-xs font-semibold text-espresso ring-1 ring-line">
                {t('Payment')}: {t(payment.status)}
              </span>
            )}
          </div>
        </div>

        <dl className="mt-5 grid grid-cols-2 gap-4 border-t border-line pt-4 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-ink-soft">{t('Customer')}</dt>
            <dd className="mt-0.5 font-semibold text-espresso">{booking.phoneNumber}</dd>
          </div>
          <div>
            <dt className="text-ink-soft">{t('Date')}</dt>
            <dd className="mt-0.5 font-semibold text-espresso">{booking.bookingDate}</dd>
          </div>
          <div>
            <dt className="text-ink-soft">{t('Time')}</dt>
            <dd className="mt-0.5 font-semibold text-espresso">{booking.startTime} – {booking.endTime}</dd>
          </div>
          <div>
            <dt className="text-ink-soft">{t('Guests')}</dt>
            <dd className="mt-0.5 font-semibold text-espresso">{booking.numberOfPeople}</dd>
          </div>
          <div>
            <dt className="text-ink-soft">{t('Duration')}</dt>
            <dd className="mt-0.5 font-semibold text-espresso">{duration} {t('min')}</dd>
          </div>
          {booking.therapistName && (
            <div>
              <dt className="text-ink-soft">{t('Therapist')}</dt>
              <dd className="mt-0.5 font-semibold text-espresso">{booking.therapistName}</dd>
            </div>
          )}
        </dl>

        {(mainCourses.length > 0 || addonCourses.length > 0) && (
          <div className="mt-5 border-t border-line pt-4">
            <h2 className="text-sm font-semibold text-espresso">{t('Itemized Services')}</h2>
            <ul className="mt-2 divide-y divide-line text-sm">
              {[...mainCourses, ...addonCourses].map(item => (
                <li key={item.courseId} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <div>
                    <span className="font-medium text-espresso">{item.courseName}</span>
                    <span className="ml-2 text-xs text-ink-soft">
                      ({t(item.courseType === 'addon' ? 'Add-on' : 'Primary service')} · {item.duration} {t('min')})
                    </span>
                  </div>
                  <span className="font-semibold text-espresso">
                    {formatCurrency(item.subtotal, locale, currency)}
                  </span>
                </li>
              ))}
            </ul>
            <div className="mt-3 flex items-center justify-between border-t border-line pt-3 text-base font-bold text-espresso">
              <span>{t('Total payable amount')}</span>
              <span>{formatCurrency(totalAmount, locale, currency)}</span>
            </div>
          </div>
        )}
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-booked/30 bg-booked-soft p-4 text-sm text-booked-deep">
          {t(error)}
        </div>
      )}

      {isConfirmed && (
        <div className="rounded-2xl border border-free/40 bg-free-soft p-6 text-center shadow-sm">
          <p className="text-xs font-bold uppercase tracking-wider text-free">
            {invoice.simulated ? t('Simulated payment successful') : t('Payment received. Thank you!')}
          </p>
          <h2 className="mt-1 text-2xl font-bold text-espresso">{t('Booking confirmed')}</h2>
          <p className="mt-2 text-sm text-espresso">{t('Points are credited after payment and your massage is completed.')}</p>
          {payment && (
            <p className="mt-2 text-sm text-espresso">
              {t('Payment reference')}: <span className="font-mono font-semibold">{payment.transactionRef}</span>
            </p>
          )}
          <div className="mt-4 flex flex-wrap justify-center gap-3">
            <Link href="/my-bookings" className="rounded-xl bg-espresso px-5 py-2.5 text-sm font-semibold text-white hover:bg-espresso-2">
              {t('Review my booking')}
            </Link>
            <Link href="/" className="rounded-xl border border-bronze px-5 py-2.5 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft">
              {t('Back to home')}
            </Link>
          </div>
        </div>
      )}

      {isExpired && (
        <div className="rounded-2xl border border-booked/30 bg-booked-soft p-6 text-center shadow-sm">
          <h2 className="text-xl font-bold text-booked-deep">{t('Payment hold expired')}</h2>
          <p className="mt-2 text-sm text-espresso">
            {t('Your 10-minute reservation expired, so this appointment slot is no longer reserved.')}
          </p>
          <Link href={`/dashboard?shopId=${booking.shopId}`} className="mt-4 inline-flex rounded-xl bg-espresso px-5 py-2.5 text-sm font-semibold text-white hover:bg-espresso-2">
            {t('Choose another available time')}
          </Link>
        </div>
      )}

      {isCancelled && (
        <div className="rounded-2xl border border-line bg-ivory p-6 text-center shadow-sm">
          <h2 className="text-xl font-bold text-espresso">{t('Booking cancelled')}</h2>
          <p className="mt-2 text-sm text-ink-soft">{t('This booking was cancelled and its hold was released.')}</p>
          <Link href="/dashboard" className="mt-4 inline-flex rounded-xl bg-espresso px-5 py-2.5 text-sm font-semibold text-white hover:bg-espresso-2">
            {t('Start a new booking')}
          </Link>
        </div>
      )}

      {isFailed && (
        <div className="rounded-2xl border border-booked/30 bg-booked-soft p-6 shadow-sm">
          <h2 className="text-lg font-bold text-booked-deep">{t('Simulated payment failed')}</h2>
          <p className="mt-1 text-sm text-espresso">
            {payment?.failureReason || t('The simulated payment attempt did not succeed. Your appointment hold is still active.')}
          </p>
          {remainingMs !== null && (
            <p className="mt-2 text-xs font-semibold text-espresso">
              {t('Hold expires in')}: <span className="font-mono">{formatCountdown(remainingMs)}</span>
            </p>
          )}
          <button
            type="button"
            onClick={() => void handleRetry()}
            disabled={submitting}
            className="mt-4 rounded-xl bg-bronze px-5 py-2.5 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50"
          >
            {t(submitting ? 'Preparing retry...' : 'Retry Payment')}
          </button>
        </div>
      )}

      {isPending && payment && (
        <div className="grid gap-5 md:grid-cols-2">
          {invoice.bank ? (
            <div className="rounded-2xl border border-line bg-white p-5 shadow-sm" data-testid="sepay-qr-panel">
              {invoice.bank.qrImageUrl && !qrImgFailed ? (
                <>
                  <p className="mb-3 text-sm text-ink-soft">
                    {t('Scan this code in your banking app. Keep the transfer note exactly as shown.')}
                  </p>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={invoice.bank.qrImageUrl}
                    alt={t('Payment QR code')}
                    onError={() => setQrImgFailed(true)}
                    className="mx-auto mb-4 h-56 w-56 rounded-xl border border-line object-contain"
                  />
                </>
              ) : (
                <div className="mb-4">
                  <SimulatedQrCode
                    payload={`SEPAY|${invoice.bank.accountNumber}|${invoice.bank.amount}|${invoice.bank.transferContent}`}
                    transactionRef={invoice.bank.transferContent}
                    bookingCode={booking.bookingCode}
                    amount={invoice.bank.amount}
                    currency={currency}
                  />
                </div>
              )}
              <dl className="space-y-1.5 text-sm">
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-soft">{t('Bank')}</dt>
                  <dd className="font-semibold text-espresso">{invoice.bank.bankName}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-soft">{t('Account number')}</dt>
                  <dd className="font-mono font-semibold text-espresso">{invoice.bank.accountNumber}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-soft">{t('Account holder')}</dt>
                  <dd className="font-semibold text-espresso">{invoice.bank.accountHolder}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-ink-soft">{t('Transfer note')}</dt>
                  <dd className="font-mono font-bold text-bronze-deep">{invoice.bank.transferContent}</dd>
                </div>
                <div className="flex justify-between gap-2 border-t border-line pt-2">
                  <dt className="text-ink-soft">{t('Amount')}</dt>
                  <dd className="font-bold text-espresso">{formatCurrency(invoice.bank.amount, locale, currency)}</dd>
                </div>
              </dl>
            </div>
          ) : (
            <SimulatedQrCode
              payload={payment.qrPayload}
              transactionRef={payment.transactionRef}
              bookingCode={booking.bookingCode}
              amount={totalAmount}
              currency={currency}
            />
          )}
          <div className="flex flex-col justify-between rounded-2xl border border-line bg-ivory p-5 shadow-sm">
            <div>
              <h2 className="text-lg font-bold text-espresso">
                {invoice.bank
                  ? (invoice.paymentEnvironment === 'test' ? 'SePay Test Mode' : t('Scan QR code'))
                  : t('Complete simulated payment')}
              </h2>
              <p className="mt-1 text-sm text-ink-soft">
                {invoice.bank
                  ? t('Waiting for the payment to arrive. This page updates by itself once the transfer is received.')
                  : t('Your slot is temporarily reserved. Complete the simulated payment before the hold expires.')}
              </p>
              {remainingMs !== null && (
                <div className="mt-4 rounded-xl bg-cream p-3 text-center">
                  <p className="text-xs uppercase tracking-wider text-ink-soft">{t('Hold countdown')}</p>
                  <p className="mt-1 font-mono text-2xl font-bold text-espresso" data-testid="hold-countdown">
                    {formatCountdown(remainingMs)}
                  </p>
                </div>
              )}
            </div>
            {invoice.simulated ? (
              <div className="mt-5 space-y-2.5">
                <button
                  type="button"
                  onClick={() => void handleSimulate('success')}
                  disabled={submitting}
                  className="w-full rounded-xl bg-espresso px-5 py-3 text-sm font-semibold text-white transition-colors hover:bg-espresso-2 disabled:opacity-50"
                >
                  {t(submitting ? 'Processing...' : 'Simulate Payment')}
                </button>
                <button
                  type="button"
                  onClick={() => void handleSimulate('failure')}
                  disabled={submitting}
                  className="w-full rounded-xl border border-booked/50 px-5 py-2.5 text-xs font-semibold text-booked-deep transition-colors hover:bg-booked-soft disabled:opacity-50"
                >
                  {t('Simulate Payment Failure')}
                </button>
              </div>
            ) : (
              <div className="mt-5">
                <button
                  type="button"
                  onClick={() => void loadInvoice()}
                  disabled={submitting}
                  className="w-full rounded-xl border border-bronze px-5 py-2.5 text-sm font-semibold text-bronze-deep transition-colors hover:bg-bronze-soft disabled:opacity-50"
                >
                  {t('Payment')}
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {paymentHistory.length > 0 && (
        <section className="rounded-2xl border border-line bg-ivory p-5 shadow-sm">
          <h2 className="text-sm font-bold text-espresso">{t('Simulated Payment Attempts')}</h2>
          <ul className="mt-3 divide-y divide-line text-xs">
            {paymentHistory.map(attempt => (
              <li key={attempt.paymentId} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span className="font-mono font-semibold text-espresso">
                  #{attempt.attemptNumber} · {attempt.transactionRef}
                </span>
                <span className="text-ink-soft">
                  {formatCurrency(attempt.amount, locale, attempt.currency)} · <strong>{t(attempt.status)}</strong>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
