'use client';
import { useCallback, useEffect, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';
import { formatVnd } from '@/lib/money';

type Row = {
  id: number; amount: number; content: string | null; bankReference: string | null; transactionTime: string | null;
  result: 'matched' | 'amount_mismatch' | 'unmatched'; paymentId: number | null; packageId: number | null; receivedAt: string | null;
};
const RESULT_LABEL = { matched: 'Matched', amount_mismatch: 'Wrong amount', unmatched: 'No matching bill' } as const;
const FILTERS = ['', 'unmatched', 'amount_mismatch', 'matched'] as const;

function AdminBankTransactions() {
  const { locale, t } = useLocale();
  const [rows, setRows] = useState<Row[]>([]);
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>('');
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try { setRows((await api.admin.getBankTransactions(filter)).data || []); setError(''); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Something went wrong. Please try again.'); }
  }, [filter]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- fetch on mount and when the filter changes
  useEffect(() => { void load(); }, [load]);

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="flex-1 space-y-6 p-8">
        <header>
          <h1 className="text-3xl font-bold text-espresso">{t('Bank transfers')}</h1>
          <p className="mt-1 text-sm text-ink-soft">{t('Every transfer the bank reported. Wrong-amount and unmatched ones need you: find the booking or package and confirm it by hand.')}</p>
        </header>
        {error && <div role="alert" className="rounded-lg border border-booked/30 bg-booked-soft p-3 text-booked-deep">{t(error)}</div>}
        <div className="flex flex-wrap gap-2" role="group" aria-label={t('Filter')}>
          {FILTERS.map(value => <button key={value || 'all'} type="button" onClick={() => setFilter(value)} aria-pressed={filter === value}
            className={`rounded-full border px-4 py-1.5 text-sm ${filter === value ? 'border-bronze bg-bronze-soft font-semibold' : 'border-line bg-white'}`}>
            {t(value ? RESULT_LABEL[value] : 'All')}</button>)}
        </div>
        {rows.length === 0 && !error && <p className="text-ink-soft">{t('No transfers yet.')}</p>}
        <div className="space-y-2">
          {rows.map(row => <div key={row.id} className="rounded-lg border border-line bg-ivory p-3 text-sm" data-testid="bank-row">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-espresso">{formatVnd(row.amount, locale)}</span>
              <span className={`rounded-full px-3 py-1 text-xs font-medium ${row.result === 'matched' ? 'bg-free-soft' : 'bg-booked-soft text-booked-deep'}`}>{t(RESULT_LABEL[row.result])}</span>
            </div>
            <p className="mt-1 text-ink-soft">{row.content || '—'}</p>
            <p className="mt-1 text-xs text-ink-soft">{row.transactionTime || row.receivedAt}{row.bankReference ? ` · ${row.bankReference}` : ''}</p>
          </div>)}
        </div>
      </main>
    </div>
  );
}

export default function Page() {
  return <RequireAuth allowedRoles={['admin']}><AdminBankTransactions /></RequireAuth>;
}
