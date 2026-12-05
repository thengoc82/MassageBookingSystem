'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import { formatLocalDate } from '@/lib/dates';
import { formatVnd } from '@/lib/money';
import type { PackagePaymentInvoice } from '@/types';

type Props = {
  packageId: number;
  initialInvoice?: PackagePaymentInvoice | null;
};

function formatCountdown(ms: number) {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

export default function PackagePaymentView({ packageId, initialInvoice = null }: Props) {
  const { locale, t } = useLocale();
  const [invoice, setInvoice] = useState<PackagePaymentInvoice | null>(initialInvoice);
  const [loading, setLoading] = useState(!initialInvoice);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [qrImgFailed, setQrImgFailed] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const loadInvoice = useCallback(async () => {
    try {
      const response = await api.packages.getPayment(packageId);
      const next: PackagePaymentInvoice = response.data || response;
      setInvoice(next);
      setQrImgFailed(false);
      setError('');
      if (next.package.status === 'active' || next.package.paid || next.payment?.status === 'PAID') {
        window.dispatchEvent(new Event('loyalty:refresh'));
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load invoice.');
    } finally {
      setLoading(false);
    }
  }, [packageId]);

  useEffect(() => {
    if (initialInvoice) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) void loadInvoice();
    });
    return () => { active = false; };
  }, [initialInvoice, loadInvoice]);

  const expiresAt = invoice?.payment?.expiresAt;
  const pkgStatus = invoice?.package.status;
  const paymentStatus = invoice?.payment?.status;
  const remainingMs = expiresAt && pkgStatus === 'pending' && paymentStatus === 'PENDING'
    ? Math.max(0, new Date(expiresAt).getTime() - nowMs)
    : null;

  useEffect(() => {
    if (!expiresAt || pkgStatus !== 'pending' || paymentStatus !== 'PENDING') return;
    const timer = setInterval(() => {
      const current = Date.now();
      setNowMs(current);
      if (new Date(expiresAt).getTime() - current <= 0) {
        void loadInvoice();
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [expiresAt, pkgStatus, paymentStatus, loadInvoice]);

  const waitingForSepay = Boolean(
    invoice?.bank && pkgStatus === 'pending' && paymentStatus === 'PENDING'
  );
  useEffect(() => {
    if (!waitingForSepay) return;
    const poll = setInterval(() => {
      void loadInvoice();
    }, 4000);
    return () => clearInterval(poll);
  }, [waitingForSepay, loadInvoice]);

  async function handleRetry() {
    if (submitting) return;
    setSubmitting(true);
    setError('');
    try {
      const response = await api.packages.createPaymentAttempt(packageId);
      setInvoice(response.data || response);
      setQrImgFailed(false);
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
        <p className="mt-2 text-sm text-espresso">{t(error || 'Could not load package.')}</p>
        <Link href="/packages" className="mt-4 inline-flex rounded-xl bg-espresso px-5 py-2.5 text-sm font-semibold text-white hover:bg-espresso-2">
          {t('View my packages')}
        </Link>
      </div>
    );
  }

  const { package: pkg, payment, paymentHistory } = invoice;
  const isConfirmed = pkg.status === 'active' || pkg.paid || payment?.status === 'PAID';
  const isCancelled = pkg.status === 'cancelled';
  const isExpired = !isConfirmed && !isCancelled && payment?.status === 'EXPIRED';
  const isFailed = !isConfirmed && !isCancelled && payment?.status === 'FAILED';
  const isPending = pkg.status === 'pending' && payment?.status === 'PENDING';

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div className="rounded-2xl border border-line bg-ivory p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-bronze">
              {invoice.paymentEnvironment === 'test' ? 'SePay Test Mode' : t('Payment')}
            </p>
            <h1 className="mt-1 font-display text-2xl font-bold text-espresso">{pkg.planName || t('{days}-day package', { days: pkg.planDays })}</h1>
            <p className="text-sm text-ink-soft">{pkg.code}{pkg.shopName ? ` · ${pkg.shopName}` : ''}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <span className="rounded-full bg-cream px-3 py-1 text-xs font-semibold text-espresso ring-1 ring-line">
              {t('Payment')}: {t(isConfirmed ? 'PAID' : (payment?.status || 'UNPAID'))}
            </span>
          </div>
        </div>

        {pkg.planDescription && <p className="mt-3 text-sm text-ink-soft">{pkg.planDescription}</p>}

        <dl className="mt-5 grid grid-cols-2 gap-4 border-t border-line pt-4 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-ink-soft">{t('Customer')}</dt>
            <dd className="mt-0.5 font-semibold text-espresso">{pkg.phoneNumber}</dd>
          </div>
          <div>
            <dt className="text-ink-soft">{t('Validity')}</dt>
            <dd className="mt-0.5 font-semibold text-espresso">{t('{days} days', { days: pkg.planDays })}</dd>
          </div>
          <div>
            <dt className="text-ink-soft">{t('Total sessions')}</dt>
            <dd className="mt-0.5 font-semibold text-espresso">{pkg.planDays} (+{pkg.bonusTicketsTotal})</dd>
          </div>
          <div>
            <dt className="text-ink-soft">{t('Massage')}</dt>
            <dd className="mt-0.5 font-semibold text-espresso">{pkg.courseName}</dd>
          </div>
          <div>
            <dt className="text-ink-soft">{t('Daily schedule')}</dt>
            <dd className="mt-0.5 font-semibold text-espresso">{pkg.slotTime} · {formatLocalDate(pkg.startDate, locale)}</dd>
          </div>
          <div>
            <dt className="text-ink-soft">{t('Total payable amount')}</dt>
            <dd className="mt-0.5 text-base font-bold text-espresso">{formatVnd(pkg.price, locale)}</dd>
          </div>
        </dl>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-booked/30 bg-booked-soft p-4 text-sm text-booked-deep">
          {t(error)}
        </div>
      )}

      {isConfirmed && (
        <div className="rounded-2xl border border-free/40 bg-free-soft p-6 text-center shadow-sm">
          <p className="text-xs font-bold uppercase tracking-wider text-free">{t('Payment received. Your package is now active.')}</p>
          <h2 className="mt-1 text-2xl font-bold text-espresso">{t('Package activated')}</h2>
          <p className="mt-2 text-sm text-espresso">{t('Your package is now active and its schedule has been reserved.')}</p>
          <p className="mt-1 text-xs text-ink-soft">{t('Points are credited for your package purchase.')}</p>
          {payment && (
            <p className="mt-2 text-sm text-espresso">
              {t('Payment reference')}: <span className="font-mono font-semibold">{payment.transactionRef}</span>
            </p>
          )}
          <div className="mt-4 flex flex-wrap justify-center gap-3">
            <Link href="/packages" className="rounded-xl bg-espresso px-5 py-2.5 text-sm font-semibold text-white hover:bg-espresso-2">
              {t('View my packages')}
            </Link>
            <Link href="/" className="rounded-xl border border-bronze px-5 py-2.5 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft">
              {t('Back to home')}
            </Link>
          </div>
        </div>
      )}

      {(isExpired || isFailed) && (
        <div className="rounded-2xl border border-booked/30 bg-booked-soft p-6 shadow-sm">
          <h2 className="text-lg font-bold text-booked-deep">
            {t(isExpired ? 'Payment hold expired' : 'Payment failed')}
          </h2>
          <p className="mt-1 text-sm text-espresso">
            {payment?.failureReason || t('The payment attempt did not succeed. Your package has not been activated yet.')}
          </p>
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

      {isCancelled && (
        <div className="rounded-2xl border border-line bg-ivory p-6 text-center shadow-sm">
          <h2 className="text-xl font-bold text-espresso">{t('Cancelled')}</h2>
          <Link href="/packages" className="mt-4 inline-flex rounded-xl bg-espresso px-5 py-2.5 text-sm font-semibold text-white hover:bg-espresso-2">
            {t('View my packages')}
          </Link>
        </div>
      )}

      {isPending && payment && (
        <div className="grid gap-5 md:grid-cols-2">
          {invoice.bank && (
            <div className="rounded-2xl border border-line bg-white p-5 shadow-sm" data-testid="sepay-qr-panel">
              {invoice.bank.qrImageUrl && !qrImgFailed && (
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
                  <dd className="font-bold text-espresso">{formatVnd(invoice.bank.amount, locale)}</dd>
                </div>
              </dl>
            </div>
          )}
          <div className="flex flex-col justify-between rounded-2xl border border-line bg-ivory p-5 shadow-sm">
            <div>
              <h2 className="text-lg font-bold text-espresso">
                {invoice.paymentEnvironment === 'test' ? 'SePay Test Mode' : t('Scan QR code')}
              </h2>
              <p className="mt-1 text-sm text-ink-soft">
                {t('Waiting for the payment to arrive. This page updates by itself once the transfer is received.')}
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
            <div className="mt-5">
              <button
                type="button"
                onClick={() => void loadInvoice()}
                disabled={submitting}
                className="w-full rounded-xl border border-bronze px-5 py-2.5 text-sm font-semibold text-bronze-deep transition-colors hover:bg-bronze-soft disabled:opacity-50"
              >
                {t('Refresh payment status')}
              </button>
            </div>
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
                  {formatVnd(attempt.amount, locale)} · <strong>{t(attempt.status)}</strong>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
