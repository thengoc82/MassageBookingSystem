'use client';
import { useCallback, useEffect, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';
import { localDateStr } from '@/lib/dates';
import type { StaffTransfer, StaffTransferSuggestion } from '@/types';

type Shop = { shopId?: number; id?: number; name: string };
const shopKey = (shop: Shop) => (shop.shopId ?? shop.id) as number;
const field = 'rounded-lg border border-line bg-white px-3 py-2 text-espresso';
const primary = 'rounded-full bg-bronze px-4 py-2 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50';
const secondary = 'rounded-full border border-bronze px-4 py-2 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft disabled:opacity-50';
const STATUS_LABEL = {
  pending: 'Held for approval', approved: 'Approved', rejected: 'Rejected', cancelled: 'Cancelled', expired: 'Hold expired',
} as const;

/** Time left on a hold as m:ss, ticking once a second. */
function HoldTimer({ until }: { until: string | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!until) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [until]);
  if (!until) return null;
  const left = Math.max(0, Math.floor((new Date(until).getTime() - now) / 1000));
  return <span className="ml-2 font-mono text-xs text-bronze-deep" data-testid="hold-timer">{Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}</span>;
}

function AdminTransfers() {
  const { t } = useLocale();
  const [shops, setShops] = useState<Shop[]>([]);
  const [shopId, setShopId] = useState<number | ''>('');
  const [date, setDate] = useState(() => localDateStr(new Date(Date.now() + 86400000)));
  const [startTime, setStartTime] = useState('12:00');
  const [duration, setDuration] = useState(60);
  const [suggestions, setSuggestions] = useState<StaffTransferSuggestion[] | null>(null);
  const [transfers, setTransfers] = useState<StaffTransfer[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try { setTransfers((await api.admin.getStaffTransfers()).data || []); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load transfers.'); }
  }, []);

  useEffect(() => {
    api.shops.getAll().then(r => setShops(r.data || [])).catch(() => undefined);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch; load() sets state after the await
    void load();
  }, [load]);

  async function search(event: React.FormEvent) {
    event.preventDefault();
    if (!shopId) return;
    setBusy(true); setError('');
    try {
      const response = await api.admin.suggestStaffTransfers(Number(shopId), { date, startTime, duration: String(duration) });
      setSuggestions(response.data || []);
    } catch (cause) {
      setSuggestions(null);
      setError(cause instanceof Error ? cause.message : 'Could not look for staff.');
    } finally { setBusy(false); }
  }

  async function act(run: () => Promise<unknown>) {
    setBusy(true); setError('');
    try { await run(); await load(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Something went wrong. Please try again.'); }
    finally { setBusy(false); }
  }

  const requestTransfer = (suggestion: StaffTransferSuggestion) => act(async () => {
    await api.admin.requestStaffTransfer({ therapistId: suggestion.therapistId, toShopId: Number(shopId), date, startTime, duration });
    setSuggestions(null);
  });

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="flex-1 space-y-8 p-8">
        <header>
          <h1 className="text-3xl font-bold text-espresso">{t('Staff transfers')}</h1>
          <p className="mt-1 text-sm text-ink-soft">{t('When a branch has free beds but no free staff, borrow a therapist from another branch. Travel takes 45 minutes each way, and a request holds the therapist for 30 minutes.')}</p>
        </header>
        {error && <div role="alert" className="rounded-lg border border-booked/30 bg-booked-soft p-3 text-booked-deep">{t(error)}</div>}

        <form onSubmit={search} className="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-ivory p-4" aria-label={t('Find staff')}>
          <label className="text-sm">{t('Branch that needs staff')}<br />
            <select className={field} value={shopId} onChange={e => setShopId(e.target.value ? Number(e.target.value) : '')} required>
              <option value="">{t('Choose a branch')}</option>
              {shops.map(shop => <option key={shopKey(shop)} value={shopKey(shop)}>{shop.name}</option>)}
            </select>
          </label>
          <label className="text-sm">{t('Date')}<br /><input className={field} type="date" min={localDateStr()} value={date} onChange={e => setDate(e.target.value)} required /></label>
          <label className="text-sm">{t('Time')}<br /><input className={field} type="time" value={startTime} onChange={e => setStartTime(e.target.value)} required /></label>
          <label className="text-sm">{t('Minutes')}<br /><input className={`${field} w-24`} type="number" min={15} step={15} value={duration} onChange={e => setDuration(Number(e.target.value))} required /></label>
          <button type="submit" className={primary} disabled={busy || !shopId}>{t('Find staff')}</button>
        </form>

        {suggestions && <section aria-label={t('Suggested staff')} className="space-y-2">
          <h2 className="text-xl font-semibold text-espresso">{t('Suggested staff')}</h2>
          {suggestions.length === 0 && <p className="text-ink-soft">{t('No therapist from another branch is free for that time.')}</p>}
          {suggestions.map(item => <div key={item.therapistId} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-ivory p-3" data-testid="suggestion">
            <div>
              <div className="font-semibold text-espresso">{item.name}</div>
              <div className="text-xs text-ink-soft">{item.fromShopName} · {t('{minutes} min travel each way', { minutes: item.travelMinutes })}</div>
            </div>
            <button type="button" className={primary} disabled={busy} onClick={() => void requestTransfer(item)}>{t('Request transfer')}</button>
          </div>)}
        </section>}

        <section aria-label={t('Transfer requests')} className="space-y-2">
          <h2 className="text-xl font-semibold text-espresso">{t('Transfer requests')}</h2>
          {transfers.length === 0 && <p className="text-ink-soft">{t('No transfers yet.')}</p>}
          {transfers.map(item => <div key={item.transferId} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-ivory p-4" data-testid="transfer">
            <div>
              <div className="font-semibold text-espresso">{item.therapistName} · {item.fromShopName} → {item.toShopName}</div>
              <div className="text-xs text-ink-soft">
                {item.date} · {item.startTime}–{item.endTime} · {t(STATUS_LABEL[item.status])}
                {item.status === 'pending' && <HoldTimer until={item.holdExpiresAt} />}
              </div>
            </div>
            <div className="flex gap-2">
              {(item.status === 'pending' || item.status === 'expired') && <button type="button" className={primary} disabled={busy} onClick={() => void act(() => api.admin.decideStaffTransfer(item.transferId, 'approve'))}>{t('Approve')}</button>}
              {item.status === 'pending' && <button type="button" className={secondary} disabled={busy} onClick={() => void act(() => api.admin.decideStaffTransfer(item.transferId, 'reject'))}>{t('Reject')}</button>}
              {(item.status === 'pending' || item.status === 'approved') && <button type="button" className={secondary} disabled={busy} onClick={() => void act(() => api.admin.decideStaffTransfer(item.transferId, 'cancel'))}>{t('Cancel')}</button>}
            </div>
          </div>)}
        </section>
      </main>
    </div>
  );
}

export default function Page() {
  return <RequireAuth allowedRoles={['admin']}><AdminTransfers /></RequireAuth>;
}
