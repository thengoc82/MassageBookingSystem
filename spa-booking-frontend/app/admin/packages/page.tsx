'use client';
import { useCallback, useEffect, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import AdminPackageForm from '@/components/AdminPackageForm';
import { api } from '@/lib/api';
import { formatVnd } from '@/lib/money';
import type { MembershipPackage } from '@/types';

const FILTERS = ['pending', 'active', 'cancelled'] as const;
const STATUS_LABEL = { pending: 'Awaiting payment', active: 'Active', cancelled: 'Cancelled', completed: 'Completed' } as const;

function AdminPackages() {
  const { locale, t } = useLocale();
  const [status, setStatus] = useState<(typeof FILTERS)[number]>('pending');
  const [packages, setPackages] = useState<MembershipPackage[]>([]);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      setPackages((await api.admin.getPackages(status)).data || []);
      setError('');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load packages.');
    }
  }, [status]);

  // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch; load() sets state after the await
  useEffect(() => { void load(); }, [load]);

  async function confirm(pkg: MembershipPackage) {
    setBusyId(pkg.packageId);
    try { await api.admin.confirmPackage(pkg.packageId); await load(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not confirm the payment.'); }
    finally { setBusyId(null); }
  }

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="flex-1 space-y-6 p-8">
        <h1 className="text-3xl font-bold text-espresso">{t('Packages')}</h1>
        <AdminPackageForm onCreated={() => { setStatus('pending'); void load(); }} />
        <div className="flex gap-2" role="tablist">
          {FILTERS.map(filter => <button key={filter} type="button" role="tab" aria-selected={status === filter} onClick={() => setStatus(filter)}
            className={`rounded-full px-4 py-2 text-sm font-semibold ${status === filter ? 'bg-bronze text-white' : 'border border-line bg-ivory text-espresso'}`}>{t(STATUS_LABEL[filter])}</button>)}
        </div>
        {error && <div role="alert" className="rounded-lg border border-booked/30 bg-booked-soft p-3 text-booked-deep">{t(error)}</div>}
        <div className="space-y-3">
          {packages.length === 0 && !error && <p className="text-ink-soft">{t('No packages here.')}</p>}
          {packages.map(pkg => <div key={pkg.packageId} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-ivory p-4 shadow" data-testid="admin-package">
            <div>
              <div className="font-semibold text-espresso">{pkg.code} · {pkg.phoneNumber}</div>
              <div className="text-xs text-ink-soft">
                {t('{days}-day package', { days: pkg.planDays })} · {pkg.slotTime} · {pkg.startDate} → {pkg.endDate} · {formatVnd(pkg.price, locale)}
                {pkg.paymentMethod ? ` · ${t(pkg.paymentMethod === 'cash' ? 'Cash at the counter' : pkg.paymentMethod === 'qr' ? 'Scan QR code' : 'Bank transfer')}` : ''}
              </div>
              {pkg.status === 'active' && <div className="text-xs text-ink-soft">{t('Days left')}: {pkg.remainingDays} · {t('Bonus tickets left')}: {pkg.bonusTicketsLeft}</div>}
              {pkg.status === 'cancelled' && pkg.refundAmount != null && <div className="text-xs text-booked-deep">{t('Refund: {amount}. It is returned to your original payment method within 7–15 working days.', { amount: formatVnd(pkg.refundAmount, locale) })}</div>}
            </div>
            {pkg.status === 'pending' && <button type="button" disabled={busyId === pkg.packageId} onClick={() => void confirm(pkg)}
              className="rounded-full bg-free px-5 py-2.5 text-sm font-semibold text-white hover:opacity-90 disabled:opacity-50">{t('Confirm money received')}</button>}
          </div>)}
        </div>
      </main>
    </div>
  );
}

export default function Page() {
  return <RequireAuth allowedRoles={['admin']}><AdminPackages /></RequireAuth>;
}
