'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import { formatVnd } from '@/lib/money';
import type { Bill, PaymentMethod, PaymentQuote } from '@/types';

const cardClass = 'rounded-3xl border border-line bg-ivory p-6 shadow-sm';
const METHODS: { value: PaymentMethod; label: string }[] = [
  { value: 'cash', label: 'Cash at the counter' },
  { value: 'qr', label: 'Scan QR code' },
  { value: 'bank_transfer', label: 'Bank transfer' },
];
const STATUS_LABEL = {
  unpaid: 'Unpaid', pending: 'Awaiting confirmation', paid: 'Paid', refunded: 'Refunded', package: 'Covered by package',
} as const;
const STATUS_CLASS = {
  unpaid: 'bg-nobed-soft text-espresso', pending: 'bg-nobed-soft text-espresso',
  paid: 'bg-free-soft text-espresso', refunded: 'bg-off text-espresso', package: 'bg-free-soft text-espresso',
} as const;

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
  const [method, setMethod] = useState<PaymentMethod>('cash');
  const [points, setPoints] = useState(0);
  const [quote, setQuote] = useState<PaymentQuote | null>(null);
  const [quoteError, setQuoteError] = useState('');
  const [busy, setBusy] = useState(false);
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

  // A bank transfer is confirmed by the bank's notification, not by this page: check again while we wait,
  // and tell the customer the moment the money is recognised.
  const [justPaid, setJustPaid] = useState(false);
  const lastStatus = useRef<string | null>(null);
  const waitingForBank = bill?.status === 'pending' && bill.payment?.method !== 'cash';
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

  const canPay = bill && bill.booking.status !== 'Cancelled' && (bill.status === 'unpaid' || bill.status === 'pending');

  useEffect(() => {
    if (!canPay) return;
    let active = true;
    api.bookings.getPaymentQuote(bookingId, points, customerView)
      .then(response => { if (active) { setQuote(response.data || response); setQuoteError(''); } })
      .catch((cause: { message?: string; details?: { maxPoints?: number } }) => {
        if (!active) return;
        setQuoteError(cause.message || 'Could not price this bill.');
        if (typeof cause.details?.maxPoints === 'number') setPoints(cause.details.maxPoints);
      });
    return () => { active = false; };
  }, [bookingId, customerView, canPay, points]);

  async function act(run: () => Promise<{ data?: Bill } | Bill>) {
    setBusy(true);
    setError('');
    try {
      const response = await run();
      setBill(('data' in response && response.data ? response.data : response) as Bill);
      onChanged?.();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Payment failed. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  const pay = (confirm: boolean) => act(() => api.bookings.createPayment(
    bookingId, { method, pointsToUse: points, ...(confirm ? { confirm: true } : {}) }, customerView));
  const [notYet, setNotYet] = useState(false);
  const checkTransfer = () => act(async () => {
    setNotYet(false);
    const response = await api.bookings.checkPayment(bookingId, customerView);
    if ((response.data || response).status !== 'paid') setNotYet(true);
    return response;
  });
  const confirmReceived = () => act(async () => {
    await api.admin.confirmPayment(bill!.payment!.paymentId);
    return api.bookings.getBill(bookingId, customerView);
  });

  if (!bill) {
    return <div className={cardClass} data-testid="payment-panel">
      {error ? <p role="alert" className="text-sm text-booked-deep">{t(error)}</p> : <p className="text-sm text-ink-soft">{t('Loading...')}</p>}
    </div>;
  }

  const bank = bill.payment?.status === 'pending' ? bill.payment.bank : undefined;
  const multiGuest = bill.booking.numberOfPeople > 1;
  const staff = !customerView;
  const pendingCash = bill.status === 'pending' && bill.payment?.method === 'cash';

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
        <span className={`rounded-full px-3 py-1 text-xs font-medium ${STATUS_CLASS[bill.status]}`} data-testid="payment-status">{t(STATUS_LABEL[bill.status])}</span>
      </div>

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
        {bill.method && <p>{t('Paid by')}: {t(METHODS.find(m => m.value === bill.method)?.label || '')}</p>}
        {bill.earned && <p data-testid="points-earned">{t('Reward Points earned: {points}', { points: bill.earned.rewardPoints })}</p>}
        <button type="button" onClick={() => window.print()} className="mt-2 rounded-full border border-bronze px-4 py-2 font-semibold text-bronze-deep hover:bg-bronze-soft print:hidden">{t('Print bill')}</button>
      </div>}

      {bill.status === 'refunded' && <p className="mt-4 rounded-2xl bg-bronze-soft p-3 text-sm text-espresso">{t('This payment was refunded in full.')}</p>}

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
        <button type="button" disabled={busy} onClick={() => void checkTransfer()} data-testid="check-transfer"
          className="mt-3 rounded-full bg-bronze px-5 py-2.5 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50">{t(busy ? 'Checking...' : 'I have transferred - check payment')}</button>
        {notYet && <p role="status" className="mt-2 text-sm text-ink-soft">{t('Not received yet. It can take a few seconds after you transfer; try again shortly.')}</p>}
      </div>}
      {pendingCash && <p className="mt-4 rounded-2xl bg-nobed-soft p-3 text-sm text-espresso print:hidden">{t('You will pay at the counter after your visit.')}</p>}

      {canPay && <div className="mt-5 space-y-4 border-t border-line pt-4 print:hidden">
        <fieldset>
          <legend className="mb-2 text-sm font-semibold text-espresso">{t('Choose how to pay')}</legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {METHODS.map(option => <label key={option.value}
              className={`flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-2.5 text-sm ${method === option.value ? 'border-bronze bg-bronze-soft' : 'border-line bg-white'}`}>
              <input type="radio" name="payment-method" value={option.value} checked={method === option.value} onChange={() => setMethod(option.value)} />
              {t(option.label)}
            </label>)}
          </div>
        </fieldset>

        {quote && quote.pointsBalance > 0 && <div>
          <label htmlFor="points-to-use" className="mb-1 block text-sm font-semibold text-espresso">{t('Use Reward Points')}</label>
          <div className="flex flex-wrap items-center gap-2">
            <input id="points-to-use" type="number" min={0} max={quote.maxPoints} value={points}
              onChange={event => setPoints(Math.max(0, Math.floor(Number(event.target.value) || 0)))}
              className="w-32 rounded-xl border border-line bg-white px-3 py-2 text-espresso" />
            <button type="button" onClick={() => setPoints(quote.maxPoints)} className="rounded-full border border-bronze px-4 py-2 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft">{t('Use maximum')}</button>
          </div>
          <p className="mt-1 text-xs text-ink-soft">{t('You have {balance} points; up to {max} can be used on this bill.', { balance: quote.pointsBalance, max: quote.maxPoints })}</p>
        </div>}
        {quoteError && <p role="alert" className="text-sm text-booked-deep">{t(quoteError)}</p>}

        {quote && <div className="rounded-2xl bg-cream p-3 text-sm" data-testid="payment-preview">
          <Row label={t('Total to pay')} value={money(quote.amount)} />
          <Row label={t('Reward Points you will earn')} value={String(quote.willEarnRewardPoints)} />
        </div>}

        <div className="flex flex-wrap gap-3">
          <button type="button" disabled={busy || !!quoteError} onClick={() => void pay(false)}
            className="rounded-full bg-bronze px-5 py-2.5 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50">{t(busy ? 'Working...' : 'Pay now')}</button>
          {staff && <button type="button" disabled={busy || !!quoteError} onClick={() => void pay(true)}
            className="rounded-full border border-bronze px-5 py-2.5 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft disabled:opacity-50">{t('Record payment received')}</button>}
          {staff && bill.status === 'pending' && <button type="button" disabled={busy} onClick={() => void confirmReceived()}
            className="rounded-full bg-free px-5 py-2.5 text-sm font-semibold text-white hover:opacity-90 disabled:opacity-50">{t('Confirm money received')}</button>}
        </div>
      </div>}

      {error && <p role="alert" className="mt-3 text-sm text-booked-deep">{t(error)}</p>}
    </div>
  );
}
