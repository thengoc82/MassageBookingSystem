'use client';

import { useCallback, useEffect, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import AdminPackageForm from '@/components/AdminPackageForm';
import { api } from '@/lib/api';
import { formatLocalDate } from '@/lib/dates';
import { formatVnd } from '@/lib/money';
import type { MembershipPackage, PackagePlan } from '@/types';

const FILTERS = ['all', 'pending', 'active', 'cancelled'] as const;
const STATUS_LABEL = { pending: 'Awaiting payment', active: 'Active', cancelled: 'Cancelled', completed: 'Completed' } as const;
const field = 'mt-1 w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-espresso focus-visible:outline-bronze';
const primary = 'rounded-lg bg-bronze px-4 py-2 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50';
const secondary = 'rounded-lg border border-line bg-white px-4 py-2 text-sm font-semibold text-espresso hover:bg-bronze-soft disabled:opacity-50';
const panel = 'min-w-0 rounded-xl border border-line bg-ivory p-4 sm:p-5';

type PlanDraft = { name: string; description: string; days: number; baseDayPrice: number; discountPercent: number; price: number; bonusTickets: number; isActive: boolean };
const emptyPlan = (): PlanDraft => ({ name: '', description: '', days: 30, baseDayPrice: 300000, discountPercent: 0, price: 0, bonusTickets: 0, isActive: true });
const toDraft = (plan: PackagePlan): PlanDraft => ({ name: plan.name || '', description: plan.description || '', days: plan.days,
  baseDayPrice: plan.baseDayPrice, discountPercent: plan.discountPercent, price: plan.price,
  bonusTickets: plan.bonusTickets, isActive: plan.isActive !== false });

function AdminPackages() {
  const { locale, t } = useLocale();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>('all');
  const [plans, setPlans] = useState<PackagePlan[]>([]);
  const [packages, setPackages] = useState<MembershipPackage[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [editingPlanId, setEditingPlanId] = useState<number | null>(null);
  const [draft, setDraft] = useState<PlanDraft>(emptyPlan);
  const [selectedPlanId, setSelectedPlanId] = useState<number | null>(null);
  const [customers, setCustomers] = useState<MembershipPackage[]>([]);
  const [customersLoading, setCustomersLoading] = useState(false);
  const [detail, setDetail] = useState<MembershipPackage | null>(null);
  const [schedule, setSchedule] = useState({ slotTime: '', startDate: '' });
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [purchaseResult, planResult] = await Promise.all([
        api.admin.getPackages(filter === 'all' ? undefined : filter), api.admin.getPackagePlans(),
      ]);
      setPackages(purchaseResult.data || []);
      setPlans(planResult.data || []);
      setError('');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load packages.'); }
    finally { setLoading(false); }
  }, [filter]);

  // eslint-disable-next-line react-hooks/set-state-in-effect -- load() updates state after its requests
  useEffect(() => { void load(); }, [load]);

  async function savePlan(event: React.FormEvent) {
    event.preventDefault();
    const current = plans.find(plan => plan.planId === editingPlanId);
    if (current?.isActive !== false && !draft.isActive && !window.confirm(t('Deactivate {name}? Existing purchases will stay valid.', { name: draft.name }))) return;
    setSaving(true); setError(''); setNotice('');
    try {
      await api.admin.savePackagePlan(draft, editingPlanId ?? undefined);
      await load();
      setNotice('Package plan saved.');
      setEditingPlanId(null); setDraft(emptyPlan());
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not save plan.'); }
    finally { setSaving(false); }
  }

  async function showCustomers(planId: number) {
    setSelectedPlanId(planId); setCustomersLoading(true);
    try { setCustomers((await api.admin.getPackagePlanPurchases(planId)).data || []); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load customers.'); }
    finally { setCustomersLoading(false); }
  }

  async function showDetail(id: number) {
    try {
      const pkg = (await api.admin.getPackage(id)).data as MembershipPackage;
      setDetail(pkg); setSchedule({ slotTime: pkg.slotTime, startDate: pkg.startDate });
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load package.'); }
  }

  async function saveSchedule() {
    if (!detail) return;
    setBusyId(detail.packageId); setError(''); setNotice('');
    try {
      await api.admin.updatePackage(detail.packageId, schedule);
      await showDetail(detail.packageId); await load();
      setNotice('Schedule updated.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not update schedule.'); }
    finally { setBusyId(null); }
  }

  async function confirm(pkg: MembershipPackage) {
    setBusyId(pkg.packageId); setError(''); setNotice('');
    try {
      await api.admin.confirmPackage(pkg.packageId); await load();
      if (detail?.packageId === pkg.packageId) await showDetail(pkg.packageId);
      setNotice('Payment confirmed.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not confirm the payment.'); }
    finally { setBusyId(null); }
  }

  return (
    <div className="flex min-h-screen bg-cream">
      <AdminSidebar />
      <main className="min-w-0 flex-1 space-y-7 px-4 py-6 sm:px-8 sm:py-8">
        <header><p className="text-xs font-bold uppercase tracking-[0.18em] text-bronze">{t('Packages')}</p>
          <h1 className="mt-1 font-display text-3xl font-semibold text-espresso">{t('Package Management')}</h1>
          <p className="mt-2 max-w-2xl text-sm text-ink-soft">{t('Manage offers and review customer purchases without changing existing terms.')}</p></header>
        {error && <p role="alert" className="rounded-lg bg-booked-soft px-4 py-3 text-sm text-booked-deep">{locale === 'vi' && t(error) === error ? t('Could not load packages.') : t(error)}</p>}
        {notice && <p role="status" className="rounded-lg bg-free-soft px-4 py-3 text-sm text-espresso">{t(notice)}</p>}

        <div className="grid gap-6 xl:grid-cols-[minmax(0,1.4fr)_minmax(20rem,0.9fr)]">
          <section aria-label={t('Package list')} className={panel}>
            <div className="mb-4 flex items-center justify-between gap-3"><div><h2 className="text-lg font-semibold">{t('Package list')}</h2><p className="text-sm text-ink-soft">{t('Package definitions')}</p></div>
              <button type="button" className={secondary} onClick={() => { setEditingPlanId(null); setDraft(emptyPlan()); }}>{t('Add package')}</button></div>
            {loading ? <p className="py-8 text-center text-sm text-ink-soft">{t('Loading package data...')}</p> : plans.length === 0 ?
              <p className="py-8 text-center text-sm text-ink-soft">{t('No package definitions yet.')}</p> :
              <div className="overflow-x-auto"><table className="w-full min-w-[34rem] text-left text-sm"><thead className="border-b border-line text-xs uppercase text-ink-soft"><tr>
                <th className="pb-3">{t('Plan name')}</th><th className="pb-3">{t('Validity')}</th><th className="pb-3">{t('Price')}</th><th className="pb-3">{t('Package status')}</th><th className="pb-3 text-right">{t('Edit package')}</th>
              </tr></thead><tbody>{plans.map(plan => <tr key={plan.planId} className="border-b border-line/70 last:border-0">
                <td className="py-3"><span className="font-semibold">{plan.name || t('{days} days', { days: plan.days })}</span>{plan.description && <span className="block max-w-xs truncate text-xs text-ink-soft">{plan.description}</span>}</td>
                <td className="py-3">{t('{days} days', { days: plan.days })}</td><td className="py-3 tabular-nums">{formatVnd(plan.price, locale)}</td>
                <td className="py-3"><span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${plan.isActive === false ? 'bg-off text-ink-soft' : 'bg-free-soft text-free'}`}>{t(plan.isActive === false ? 'Plan inactive' : 'Plan active')}</span></td>
                <td className="py-3 text-right"><button type="button" className="font-semibold text-bronze-deep hover:underline" onClick={() => { setEditingPlanId(plan.planId ?? null); setDraft(toDraft(plan)); }}>{t('Edit package')}</button></td>
              </tr>)}</tbody></table></div>}
          </section>

          <section aria-label={t(editingPlanId ? 'Edit package' : 'Add package')} className={panel}>
            <h2 className="text-lg font-semibold">{t(editingPlanId ? 'Edit package' : 'Add package')}</h2>
            <p className="mt-1 text-sm text-ink-soft">{t(editingPlanId ? 'Edit plan' : 'Create plan')}</p>
            <form onSubmit={savePlan} aria-label={t('Edit plan')} className="mt-4 space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-sm font-medium sm:col-span-2">{t('Plan name')}<input className={field} value={draft.name} onChange={e => setDraft({ ...draft, name: e.target.value })} required maxLength={100} /></label>
                <label className="text-sm font-medium sm:col-span-2">{t('Description')}<textarea className={field} rows={2} value={draft.description} onChange={e => setDraft({ ...draft, description: e.target.value })} maxLength={500} /></label>
                {([['days', 'Validity (days)'], ['baseDayPrice', 'Base daily price (VND)'], ['discountPercent', 'Discount (%)'], ['price', 'Package price (VND)'], ['bonusTickets', 'Bonus tickets']] as const).map(([key, label]) =>
                  <label key={key} className="text-sm font-medium">{t(label)}<input className={field} type="number" min={key === 'days' ? 1 : 0} max={key === 'discountPercent' ? 100 : undefined} value={draft[key]}
                    onChange={e => setDraft({ ...draft, [key]: Number(e.target.value) })} required /></label>)}
              </div>
              <label className="flex items-center gap-2 border-t border-line pt-4 text-sm"><input type="checkbox" checked={draft.isActive} onChange={e => setDraft({ ...draft, isActive: e.target.checked })} />{t('Plan active')}</label>
              <div className="flex flex-wrap gap-2"><button type="submit" className={primary} disabled={saving}>{t(saving ? 'Please wait...' : editingPlanId ? 'Save plan' : 'Create package plan')}</button>
                {editingPlanId && <button type="button" className={secondary} onClick={() => void showCustomers(editingPlanId)}>{t('View customers')}</button>}</div>
            </form>
          </section>
        </div>

        <section aria-label={t('Customers who purchased')} className={panel}>
          <h2 className="text-lg font-semibold">{t('Customers who purchased')}{selectedPlanId ? ` · ${plans.find(plan => plan.planId === selectedPlanId)?.name || ''}` : ''}</h2>
          {!selectedPlanId ? <p className="mt-3 text-sm text-ink-soft">{t('Select a plan to see its customers.')}</p> : customersLoading ?
            <p className="mt-3 text-sm text-ink-soft">{t('Loading purchases...')}</p> : customers.length === 0 ?
            <p className="mt-3 text-sm text-ink-soft">{t('No customers have purchased this plan.')}</p> :
            <div className="mt-3 overflow-x-auto"><table className="w-full min-w-[34rem] text-left text-sm"><thead className="border-b border-line text-xs uppercase text-ink-soft"><tr>
              <th className="pb-2">{t('Customer')}</th><th className="pb-2">{t('Package status')}</th><th className="pb-2">{t('Sessions used')}</th><th className="pb-2">{t('Expiration date')}</th>
            </tr></thead><tbody>{customers.map(pkg => <tr key={pkg.packageId} className="border-b border-line/70 last:border-0">
              <td className="py-2 font-medium">{pkg.phoneNumber}<span className="block text-xs text-ink-soft">{pkg.code}</span></td><td className="py-2">{t(STATUS_LABEL[pkg.status])}</td>
              <td className="py-2 tabular-nums">{pkg.usedDays}/{pkg.planDays}</td><td className="py-2">{formatLocalDate(pkg.endDate, locale)}</td>
            </tr>)}</tbody></table></div>}
        </section>

        <details className={panel}><summary className="cursor-pointer text-lg font-semibold">{t('Sell a package')}</summary><div className="mt-4"><AdminPackageForm onCreated={() => { setFilter('pending'); void load(); }} /></div></details>

        <section aria-label={t('All purchases')} className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-lg font-semibold">{t('All purchases')}</h2>
            <div className="flex flex-wrap gap-1" role="tablist" aria-label={t('Package status')}>{FILTERS.map(value => <button key={value} type="button" role="tab" aria-selected={filter === value} onClick={() => setFilter(value)}
              className={`rounded-lg px-3 py-1.5 text-sm font-semibold ${filter === value ? 'bg-espresso text-white' : 'text-ink-soft hover:bg-bronze-soft'}`}>{t(value === 'all' ? 'All statuses' : STATUS_LABEL[value])}</button>)}</div></div>
          {loading ? <p className="py-8 text-center text-sm text-ink-soft">{t('Loading purchases...')}</p> : packages.length === 0 ?
            <p className="py-8 text-center text-sm text-ink-soft">{t('No packages here.')}</p> :
            <div className="mt-4 overflow-x-auto"><table className="w-full min-w-[45rem] text-left text-sm"><thead className="border-b border-line text-xs uppercase text-ink-soft"><tr>
              <th className="pb-3">{t('Customer')}</th><th className="pb-3">{t('Daily schedule')}</th><th className="pb-3">{t('Package status')}</th><th className="pb-3">{t('Remaining sessions')}</th><th className="pb-3">{t('Expiration date')}</th><th className="pb-3 text-right">{t('Package usage history')}</th>
            </tr></thead><tbody>{packages.map(pkg => <tr key={pkg.packageId} className="border-b border-line/70 last:border-0" data-testid="admin-package">
              <td className="py-3 font-semibold">{pkg.phoneNumber}<span className="block text-xs font-normal text-ink-soft">{pkg.code}</span></td>
              <td className="py-3">{pkg.slotTime} · {formatLocalDate(pkg.startDate, locale)}</td><td className="py-3">{t(STATUS_LABEL[pkg.status])}</td>
              <td className="py-3 tabular-nums">{pkg.remainingDays}</td><td className="py-3">{formatLocalDate(pkg.endDate, locale)}</td>
              <td className="py-3 text-right"><div className="flex justify-end gap-2">{pkg.status === 'pending' && <button type="button" className={primary} disabled={busyId === pkg.packageId} onClick={() => void confirm(pkg)}>{t('Confirm money received')}</button>}
                <button type="button" className={secondary} onClick={() => void showDetail(pkg.packageId)}>{t('View usage')}</button></div></td>
            </tr>)}</tbody></table></div>}
        </section>

        {detail && <section aria-label={t('Package usage history')} className={panel}>
          <div className="flex items-start justify-between gap-3"><div><h2 className="text-lg font-semibold">{t('Package usage history')} · {detail.code}</h2>
            <p className="mt-1 text-sm text-ink-soft">{detail.phoneNumber} · {t('Sessions used')}: {detail.usedDays}/{detail.planDays} · {t('Expiration date')}: {formatLocalDate(detail.endDate, locale)}</p></div>
            <button type="button" className="text-xl text-ink-soft" onClick={() => setDetail(null)} aria-label={t('Close')}>×</button></div>
          {detail.status === 'pending' && <div className="mt-4 grid items-end gap-3 border-t border-line pt-4 sm:grid-cols-[1fr_1fr_auto]">
            <label className="text-sm font-medium">{t('Daily time')}<input className={field} type="time" value={schedule.slotTime} onChange={e => setSchedule({ ...schedule, slotTime: e.target.value })} /></label>
            <label className="text-sm font-medium">{t('Start date')}<input className={field} type="date" value={schedule.startDate} onChange={e => setSchedule({ ...schedule, startDate: e.target.value })} /></label>
            <button type="button" className={primary} disabled={busyId === detail.packageId} onClick={() => void saveSchedule()}>{t('Save schedule')}</button></div>}
          {!detail.bookings?.length ? <p className="mt-4 text-sm text-ink-soft">{t('No usage history yet.')}</p> :
            <div className="mt-4 max-h-72 overflow-auto"><table className="w-full min-w-[30rem] text-left text-sm"><thead className="border-b border-line text-xs uppercase text-ink-soft"><tr>
              <th className="pb-2">{t('Date')}</th><th className="pb-2">{t('Time')}</th><th className="pb-2">{t('Package status')}</th><th className="pb-2">{t('Booking code')}</th>
            </tr></thead><tbody>{detail.bookings.map(booking => <tr key={booking.bookingId} className="border-b border-line/70 last:border-0">
              <td className="py-2">{formatLocalDate(booking.bookingDate, locale)}</td><td className="py-2">{booking.startTime}</td><td className="py-2">{t(booking.status)}</td><td className="py-2 font-mono">{booking.bookingCode}</td>
            </tr>)}</tbody></table></div>}
        </section>}
      </main>
    </div>
  );
}

export default function Page() {
  return <RequireAuth allowedRoles={['admin']}><AdminPackages /></RequireAuth>;
}
