'use client';

import { useCallback, useEffect, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';
import { formatLocalDate, localDateStr } from '@/lib/dates';
import type { StaffTransfer, StaffTransferSuggestion } from '@/types';

type Shop = { shopId?: number; id?: number; shopName: string };
type Course = { courseId: number; courseName: string };
type Employee = { therapistId: number; name: string; shopId: number; status: string };
const shopKey = (shop: Shop) => (shop.shopId ?? shop.id) as number;
const field = 'mt-1 w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-espresso focus-visible:outline-bronze';
const primary = 'rounded-lg bg-bronze px-4 py-2 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50';
const secondary = 'rounded-lg border border-line bg-white px-4 py-2 text-sm font-semibold text-espresso hover:bg-bronze-soft disabled:opacity-50';
const panel = 'min-w-0 rounded-xl border border-line bg-ivory p-4 sm:p-5';
const statusKey = { pending: 'Assignment pending', approved: 'Assignment approved', rejected: 'Assignment rejected', cancelled: 'Assignment cancelled', expired: 'Assignment expired' } as const;
const periodKey = { all: 'All assignments', active: 'Active assignments', upcoming: 'Upcoming assignments', completed: 'Completed assignments' } as const;

function HoldTimer({ until }: { until: string | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!until) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [until]);
  if (!until) return null;
  const left = Math.max(0, Math.floor((new Date(until).getTime() - now) / 1000));
  return <span className="ml-2 font-mono text-xs text-bronze-deep" data-testid="hold-timer">{Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}</span>;
}

function AdminTransfers() {
  const { locale, t } = useLocale();
  const [shops, setShops] = useState<Shop[]>([]);
  const [shopsLoaded, setShopsLoaded] = useState(false);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [shopId, setShopId] = useState<number | ''>('');
  const [date, setDate] = useState(() => localDateStr(new Date(Date.now() + 86400000)));
  const [endDate, setEndDate] = useState(() => localDateStr(new Date(Date.now() + 86400000)));
  const [startTime, setStartTime] = useState('12:00');
  const [duration, setDuration] = useState(60);
  const [reason, setReason] = useState('');
  const [courseId, setCourseId] = useState<number | ''>('');
  const [period, setPeriod] = useState<keyof typeof periodKey>('all');
  const [suggestions, setSuggestions] = useState<StaffTransferSuggestion[] | null>(null);
  const [transfers, setTransfers] = useState<StaffTransfer[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    try { setTransfers((await api.admin.getStaffTransfers()).data || []); setError(''); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load transfers.'); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => {
    let active = true;
    api.shops.getAll().then(async result => {
      const rows: Shop[] = result.data || [];
      if (active) { setShops(rows); setShopsLoaded(true); }
      const staff = await Promise.all(rows.map(shop => api.admin.getTherapists(shopKey(shop)).then(response => response.data || []).catch(() => [])));
      if (active) setEmployees(staff.flat());
    }).catch(() => { if (active) { setError('Could not load shops.'); setShopsLoaded(true); } });
    // eslint-disable-next-line react-hooks/set-state-in-effect -- load() updates state after its request
    void load();
    return () => { active = false; };
  }, [load]);

  useEffect(() => {
    if (!shopId) return;
    let active = true;
    api.shops.getCourses(Number(shopId), 'main').then(result => { if (active) setCourses(result.data || []); })
      .catch(() => { if (active) setCourses([]); });
    return () => { active = false; };
  }, [shopId]);

  async function search(event: React.FormEvent) {
    event.preventDefault();
    if (!shopId) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const response = await api.admin.suggestStaffTransfers(Number(shopId), { date, startTime, duration: String(duration),
        ...(courseId ? { courseId: String(courseId) } : {}) });
      setSuggestions(response.data || []);
    } catch (cause) { setSuggestions(null); setError(cause instanceof Error ? cause.message : 'Could not look for staff.'); }
    finally { setBusy(false); }
  }

  async function requestAssignment(person: StaffTransferSuggestion) {
    setBusy(true); setError(''); setNotice('');
    try {
      await api.admin.requestStaffTransfer({ therapistId: person.therapistId, toShopId: Number(shopId), date, endDate,
        startTime, duration, reason, ...(courseId ? { courseId } : {}) });
      setSuggestions(null); await load(); setNotice('Assignment requested.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not update assignment.'); }
    finally { setBusy(false); }
  }

  async function decide(item: StaffTransfer, action: 'approve' | 'reject' | 'cancel') {
    if (action === 'reject' && !window.confirm(t('Reject this assignment?'))) return;
    if (action === 'cancel' && !window.confirm(t('Cancel this assignment? Existing bookings at the destination will prevent cancellation.'))) return;
    setBusy(true); setError(''); setNotice('');
    try {
      await api.admin.decideStaffTransfer(item.transferId, action);
      await load();
      setNotice({ approve: 'Assignment approved notice.', reject: 'Assignment rejected notice.', cancel: 'Assignment cancelled notice.' }[action]);
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not update assignment.'); }
    finally { setBusy(false); }
  }

  const visible = transfers.filter(item => period === 'all' || item.period === period);
  return (
    <div className="flex min-h-screen bg-cream">
      <AdminSidebar />
      <main className="min-w-0 flex-1 space-y-7 px-4 py-6 sm:px-8 sm:py-8">
        <header><p className="text-xs font-bold uppercase tracking-[0.18em] text-bronze">{t('Staff transfers')}</p>
          <h1 className="mt-1 font-display text-3xl font-semibold text-espresso">{t('Temporary Assignment')}</h1>
          <p className="mt-2 max-w-2xl text-sm text-ink-soft">{t('Lend qualified staff to another branch for a defined period.')}</p></header>
        {error && <p role="alert" className="rounded-lg bg-booked-soft px-4 py-3 text-sm text-booked-deep">{locale === 'vi' && t(error) === error ? t('Could not update assignment.') : t(error)}</p>}
        {notice && <p role="status" className="rounded-lg bg-free-soft px-4 py-3 text-sm text-espresso">{t(notice)}</p>}

        <div className="grid gap-6 xl:grid-cols-[minmax(0,1.45fr)_minmax(16rem,0.55fr)]">
          <section aria-label={t('Create assignment')} className={panel}>
            <h2 className="text-lg font-semibold">{t('Create assignment')}</h2>
            <form onSubmit={search} aria-label={t('Find staff')} className="mt-4 space-y-5">
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="text-sm font-medium">{t('Destination branch')}
                  <select className={field} value={shopId} onChange={e => { setCourses([]); setCourseId(''); setSuggestions(null); setShopId(e.target.value ? Number(e.target.value) : ''); }} required>
                    <option value="">{t('Choose a branch')}</option>{shops.map(shop => <option key={shopKey(shop)} value={shopKey(shop)}>{shop.shopName}</option>)}
                  </select>
                  {shopsLoaded && shops.length === 0 && <span className="mt-1 block text-xs text-ink-soft">{t('No branches available.')}</span>}
                </label>
                <label className="text-sm font-medium">{t('Required service')}
                  <select className={field} value={courseId} onChange={e => setCourseId(e.target.value ? Number(e.target.value) : '')}>
                    <option value="">{t('Any qualified service')}</option>{courses.map(course => <option key={course.courseId} value={course.courseId}>{course.courseName}</option>)}
                  </select></label>
              </div>
              <fieldset className="border-t border-line pt-4"><legend className="text-sm font-semibold text-espresso">{t('Assignment period')}</legend>
                <div className="mt-2 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  <label className="text-sm font-medium">{t('Start date')}<input className={field} type="date" min={localDateStr()} value={date} onChange={e => { setDate(e.target.value); if (endDate < e.target.value) setEndDate(e.target.value); }} required /></label>
                  <label className="text-sm font-medium">{t('End date')}<input className={field} type="date" min={date} value={endDate} onChange={e => setEndDate(e.target.value)} required /></label>
                  <label className="text-sm font-medium">{t('Start time')}<input className={field} type="time" value={startTime} onChange={e => setStartTime(e.target.value)} required /></label>
                  <label className="text-sm font-medium">{t('Duration (minutes)')}<input className={field} type="number" min={15} step={15} value={duration} onChange={e => setDuration(Number(e.target.value))} required /></label>
                </div></fieldset>
              <label className="block border-t border-line pt-4 text-sm font-medium">{t('Assignment reason')}
                <input className={field} value={reason} onChange={e => setReason(e.target.value)} placeholder={t('Staff shortage')} required maxLength={500} /></label>
              <button type="submit" className={primary} disabled={busy || !shopId}>{t(busy ? 'Please wait...' : 'Find staff')}</button>
            </form>
            {suggestions && <div className="mt-5 border-t border-line pt-4" aria-label={t('Suggested staff')}>
              <h3 className="text-sm font-semibold text-espresso">{t('Suggested staff')}</h3>
              {!suggestions.length ? <p className="mt-2 text-sm text-ink-soft">{t('No matching staff for the selected time. Try another period.')}</p> :
                <div className="mt-2 divide-y divide-line">{suggestions.map(person => <div key={person.therapistId} className="flex flex-wrap items-center justify-between gap-3 py-3" data-testid="suggestion">
                  <div><p className="font-semibold">{person.name}</p><p className="text-xs text-ink-soft">{t('Home branch')}: {person.fromShopName} · {t('{minutes} min travel each way', { minutes: person.travelMinutes })}</p></div>
                  <button type="button" className={primary} disabled={busy} onClick={() => void requestAssignment(person)}>{t('Request transfer')}</button>
                </div>)}</div>}
            </div>}
          </section>

          <details className={panel} open><summary className="cursor-pointer text-lg font-semibold">{t('Employees and home branches')}</summary>
            {employees.length === 0 ? <p className="mt-3 text-sm text-ink-soft">{t('No employees found.')}</p> :
              <div className="mt-3 max-h-80 divide-y divide-line overflow-auto text-sm">{employees.map(person => <p key={person.therapistId} className="py-2">
                <span className="font-medium">{person.name}</span><span className="block text-xs text-ink-soft">{t('Home branch')}: {shops.find(shop => shopKey(shop) === person.shopId)?.shopName || t('Unavailable')} · {t(person.status === 'active' ? 'Plan active' : 'Plan inactive')}</span>
              </p>)}</div>}
          </details>
        </div>

        <section aria-label={t('Assignment list')} className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-lg font-semibold">{t('Assignment list')}</h2>
            <div className="flex flex-wrap gap-1" role="tablist" aria-label={t('Approval status')}>{(Object.keys(periodKey) as (keyof typeof periodKey)[]).map(value => <button key={value} type="button" role="tab" aria-selected={period === value} onClick={() => setPeriod(value)}
              className={`rounded-lg px-3 py-1.5 text-sm font-semibold ${period === value ? 'bg-espresso text-white' : 'text-ink-soft hover:bg-bronze-soft'}`}>{t(periodKey[value])}</button>)}</div></div>
          {loading ? <p className="py-8 text-center text-sm text-ink-soft">{t('Loading assignments...')}</p> : !visible.length ?
            <p className="py-8 text-center text-sm text-ink-soft">{t('No assignments in this view.')}</p> :
            <div className="mt-4 overflow-x-auto"><table className="w-full min-w-[50rem] text-left text-sm"><thead className="border-b border-line text-xs uppercase text-ink-soft"><tr>
              <th className="pb-3">{t('Home branch')}</th><th className="pb-3">{t('Destination branch')}</th><th className="pb-3">{t('Assignment period')}</th><th className="pb-3">{t('Assignment reason')}</th><th className="pb-3">{t('Approval status')}</th><th className="pb-3 text-right">{t('Actions')}</th>
            </tr></thead><tbody>{visible.map(item => <tr key={item.transferId} className="border-b border-line/70 last:border-0" data-testid="transfer">
              <td className="py-3"><span className="font-semibold">{item.therapistName}</span><span className="block text-xs text-ink-soft">{item.fromShopName}</span></td>
              <td className="py-3">{item.toShopName}</td><td className="py-3 tabular-nums">{formatLocalDate(item.date, locale)}–{formatLocalDate(item.endDate || item.date, locale)}<span className="block text-xs text-ink-soft">{item.startTime}–{item.endTime}</span></td>
              <td className="max-w-48 py-3 text-ink-soft">{t(item.reason || '')}</td><td className="py-3"><span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${item.status === 'approved' ? 'bg-free-soft text-free' : item.status === 'pending' ? 'bg-bronze-soft text-bronze-deep' : 'bg-off text-ink-soft'}`}>{t(statusKey[item.status])}</span>
                {item.status === 'pending' && <HoldTimer until={item.holdExpiresAt} />}</td>
              <td className="py-3 text-right"><div className="flex justify-end gap-2">
                {(item.status === 'pending' || item.status === 'expired') && <button type="button" className={primary} disabled={busy} onClick={() => void decide(item, 'approve')}>{t('Approve')}</button>}
                {item.status === 'pending' && <button type="button" className={secondary} disabled={busy} onClick={() => void decide(item, 'reject')}>{t('Reject')}</button>}
                {(item.status === 'pending' || item.status === 'approved') && <button type="button" className={secondary} disabled={busy} onClick={() => void decide(item, 'cancel')}>{t('Cancel')}</button>}
              </div></td>
            </tr>)}</tbody></table></div>}
        </section>
      </main>
    </div>
  );
}

export default function Page() {
  return <RequireAuth allowedRoles={['admin']}><AdminTransfers /></RequireAuth>;
}
