'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import { formatVnd } from '@/lib/money';
import type { Bill } from '@/types';

const cardClass = 'rounded-3xl border border-line bg-ivory p-6 shadow-sm';
const STATUS_LABEL = {
  unpaid: 'Unpaid', pending: 'Awaiting confirmation', paid: 'Paid', refunded: 'Refunded', package: 'Covered by package',
} as const;
const STATUS_CLASS = {
  unpaid: 'bg-nobed-soft text-espresso', pending: 'bg-nobed-soft text-espresso',
  paid: 'bg-free-soft text-espresso', refunded: 'bg-off text-espresso', package: 'bg-free-soft text-espresso',
} as const;

const METHOD_LABEL: Record<string, string> = {
  cash: 'Pay at counter',
  PAY_AT_COUNTER: 'Pay at counter',
  qr: 'Scan QR code',
  QR: 'Scan QR code',
};

const INELIGIBLE_BOOKING_STATUSES = new Set(['Cancelled', 'CANCELLED', 'EXPIRED', 'NO_SHOW', 'PENDING_PAYMENT']);

function Row({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className={`flex justify-between gap-4 py-1 ${strong ? 'border-t border-line pt-2 text-lg font-bold' : 'text-sm'}`}>
      <span className={strong ? 'text-espresso' : 'text-ink-soft'}>{label}</span>
      <span className="text-right font-medium text-espresso">{value}</span>
    </div>
  );
}

interface Props {
  bookingId: number;
  /** Customer view uses the phone-verified token; staff view uses the signed-in staff token. */
  customerView: boolean;
  onChanged?: () => void;
}

export default function PaymentPanel({ bookingId, customerView, onChanged }: Props) {
  const { locale, t } = useLocale();
  const [bill, setBill] = useState<Bill | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [collectKey, setCollectKey] = useState<string | undefined>(undefined);
  const money = (amount: number) => formatVnd(amount, locale);

  const load = useCallback(async () => {
    try {
      const response = await api.bookings.getBill(bookingId, customerView);
      setBill(response.data || response);
      setError('');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load the bill.');
    }
  }, [bookingId, customerView]);

  // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch of the bill; load() sets state after the await
  useEffect(() => { void load(); }, [load]);

  // Refresh an open bank payment until the bank notification confirms it.
  const [justPaid, setJustPaid] = useState(false);
  const lastStatus = useRef<string | null>(null);
  const bank = bill?.status === 'pending' ? bill.payment?.bank : undefined;
  const waitingForBank = !!bank;
  useEffect(() => {
    if (!waitingForBank) return;
    const id = setInterval(() => { void load(); }, 4000);
    return () => clearInterval(id);
  }, [waitingForBank, load]);
  useEffect(() => {
    const status = bill?.status ?? null;
    if (lastStatus.current === 'pending' && status === 'paid') {
      setJustPaid(true);
      onChanged?.();
    }
    lastStatus.current = status;
  }, [bill?.status, onChanged]);

  async function act(run: () => Promise<{ data?: Bill } | Bill>) {
    setBusy(true);
    setError('');
    try {
      const response = await run();
      setBill(('data' in response && response.data ? response.data : response) as Bill);
      setConfirmOpen(false);
      window.dispatchEvent(new Event('loyalty:refresh'));
      onChanged?.();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Payment failed. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  const openCollectDialog = () => {
    const key = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : undefined;
    setCollectKey(key);
    setConfirmOpen(true);
  };

  const confirmCashCollection = () => act(() => api.admin.collectCashPayment(bookingId, collectKey));

  if (!bill) {
    return <div className={cardClass} data-testid="payment-panel">
      {error ? <p role="alert" className="text-sm text-booked-deep">{t(error)}</p> : <p className="text-sm text-ink-soft">{t('Loading...')}</p>}
    </div>;
  }

  const multiGuest = bill.booking.numberOfPeople > 1;
  const staff = !customerView;
  const resolvedMethod = bill.paymentMethod || (bill.method === 'cash' ? 'PAY_AT_COUNTER' : bill.method === 'qr' ? 'QR' : null);
  const methodLabel = resolvedMethod ? METHOD_LABEL[resolvedMethod] : null;
  const isPayAtCounter = resolvedMethod === 'PAY_AT_COUNTER' || (resolvedMethod === null && bill.status === 'unpaid');
  const isEligibleForCashCollection =
    staff &&
    isPayAtCounter &&
    bill.status === 'unpaid' &&
    !INELIGIBLE_BOOKING_STATUSES.has(bill.booking.status);

  return (
    <div className={cardClass} data-testid="payment-panel">
      {justPaid && <p role="status" data-testid="payment-success" className="mb-3 rounded-2xl bg-free-soft p-3 text-sm font-semibold text-espresso">{t('Payment received. Thank you!')}</p>}
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-bronze">
            {t(bill.status === 'package' ? 'Package visit' : bill.provisional ? 'Provisional bill' : 'Receipt')}
          </h3>
          {bill.billNumber && <p className="mt-1 font-display text-xl font-semibold text-espresso">{t('Bill no.')} {bill.billNumber}</p>}
        </div>
        <span className={`rounded-full px-3 py-1 text-xs font-medium ${STATUS_CLASS[bill.status]}`} data-testid="payment-status">
          {t(STATUS_LABEL[bill.status])}
        </span>
      </div>

      {methodLabel && (
        <p className="mb-3 text-sm text-ink-soft" data-testid="payment-method-display">
          {t('Payment method')}: <strong className="text-espresso">{t(methodLabel)}</strong>
        </p>
      )}

      <div className="space-y-0.5">
        {bill.lines.map((line, index) => (
          <Row key={index}
            label={`${line.name}${line.duration ? ` · ${line.duration} ${t('min')}` : ''}${multiGuest ? ` · ${t('Guest {number}', { number: line.personIndex })}` : ''}`}
            value={money(line.price)} />
        ))}
        <Row label={t('Subtotal')} value={money(bill.subtotal)} />
        {bill.tierDiscount > 0 && <Row label={t('Member discount ({tier})', { tier: t(bill.tier || '') })} value={`− ${money(bill.tierDiscount)}`} />}
        {bill.pointsDiscount > 0 && <Row label={t('Reward Points used: {points}', { points: bill.pointsUsed })} value={`− ${money(bill.pointsDiscount)}`} />}
        <Row strong label={t(bill.status === 'paid' ? 'Total paid' : 'Total to pay')} value={money(bill.amount)} />
      </div>

      {bill.status === 'paid' && <div className="mt-4 space-y-1 text-sm text-ink-soft">
        {methodLabel && <p>{t('Paid by')}: {t(methodLabel)}</p>}
        {bill.earned && <p data-testid="points-earned">{t('Reward Points earned: {points}', { points: bill.earned.rewardPoints })}</p>}
        {!bill.earned && <p>{t('Points are credited after payment and your massage is completed.')}</p>}
        <button type="button" onClick={() => window.print()} className="mt-2 rounded-full border border-bronze px-4 py-2 font-semibold text-bronze-deep hover:bg-bronze-soft print:hidden">{t('Print bill')}</button>
      </div>}

      {bill.status === 'refunded' && <p className="mt-4 rounded-2xl bg-bronze-soft p-3 text-sm text-espresso">{t('This payment was refunded in full.')}</p>}

      {customerView && isPayAtCounter && bill.status === 'unpaid' && bill.booking.status !== 'Cancelled' && bill.booking.status !== 'CANCELLED' && (
        <p className="mt-4 rounded-2xl bg-nobed-soft p-3 text-sm text-espresso print:hidden">
          {t('You will pay at the counter after your visit.')}
        </p>
      )}
      {bank && <div className="mt-5 rounded-2xl border border-line bg-white p-4 print:hidden" data-testid="bank-details">
        {bank.qrImageUrl && <>
          <p className="mb-3 text-sm text-ink-soft">{t('Scan this code in your banking app. Keep the transfer note exactly as shown.')}</p>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={bank.qrImageUrl} alt={t('Payment QR code')} className="mx-auto mb-3 h-56 w-56 rounded-xl border border-line object-contain" />
        </>}
        <Row label={t('Bank')} value={bank.bankName} />
        <Row label={t('Account number')} value={bank.accountNumber} />
        <Row label={t('Account holder')} value={bank.accountHolder} />
        <Row label={t('Transfer note')} value={bank.transferContent} />
        <Row label={t('Amount')} value={money(bank.amount)} />
        <p className="mt-3 text-sm text-ink-soft">{t('Waiting for the payment to arrive. This page updates by itself once the transfer is received.')}</p>
      </div>}

      {isEligibleForCashCollection && (
        <div className="mt-5 flex flex-wrap gap-3 border-t border-line pt-4 print:hidden">
          <button
            type="button"
            disabled={busy}
            onClick={openCollectDialog}
            data-testid="admin-collect-cash-btn"
            className="rounded-full bg-bronze px-5 py-2.5 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50"
          >
            {t('Pay at counter action')}
          </button>
        </div>
      )}

      {confirmOpen && (
        <div role="dialog" aria-modal="true" aria-labelledby="collect-cash-title" className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/40 p-4 print:hidden">
          <div className="w-full max-w-md rounded-2xl border border-line bg-ivory p-6 shadow-xl">
            <h2 id="collect-cash-title" className="font-display text-xl font-bold text-espresso">
              {t('Confirm cash payment')}
            </h2>
            <dl className="mt-4 space-y-2 rounded-xl bg-cream p-4 text-sm">
              <div className="flex justify-between gap-2">
                <dt className="text-ink-soft">{t('Booking ID')}</dt>
                <dd className="font-semibold text-espresso">#{bill.booking.bookingCode} (ID: {bill.booking.bookingId})</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-soft">{t('Customer')}</dt>
                <dd className="font-semibold text-espresso">{bill.booking.customerName || bill.booking.phoneNumber}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-soft">{t('Amount due')}</dt>
                <dd className="font-bold text-espresso">{money(bill.amount)}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-soft">{t('Payment method')}</dt>
                <dd className="font-semibold text-espresso">{t('Cash at counter method')}</dd>
              </div>
            </dl>
            <div className="mt-5 flex justify-end gap-3">
              <button
                type="button"
                disabled={busy}
                onClick={() => setConfirmOpen(false)}
                className="rounded-full border border-line px-4 py-2 text-sm font-semibold text-espresso hover:bg-cream disabled:opacity-50"
              >
                {t('Cancel')}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void confirmCashCollection()}
                data-testid="confirm-cash-collection-btn"
                className="rounded-full bg-bronze px-5 py-2 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50"
              >
                {t(busy ? 'Working...' : 'Confirm payment')}
              </button>
            </div>
          </div>
        </div>
      )}

      {error && <p role="alert" className="mt-3 text-sm text-booked-deep">{t(error)}</p>}
    </div>
  );
}
