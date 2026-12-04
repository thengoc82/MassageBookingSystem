'use client';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import { localDateStr } from '@/lib/dates';
import { formatVnd } from '@/lib/money';
import type { PackagePlan } from '@/types';

type Shop = { shopId?: number; id?: number; shopName: string };
type Course = { courseId: number; courseName: string; durations?: { duration: number }[] };
type CustomerRow = { customerId: number; phoneNumber: string; memberRank?: string };

const field = 'mt-1 w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-espresso focus-visible:outline-bronze';
const shopKey = (shop: Shop) => (shop.shopId ?? shop.id) as number;

/** Lets staff sell a package to a customer at the counter. */
export default function AdminPackageForm({ onCreated }: { onCreated: () => void }) {
  const router = useRouter();
  const { locale, t } = useLocale();
  const [customers, setCustomers] = useState<CustomerRow[]>([]);
  const [plans, setPlans] = useState<PackagePlan[]>([]);
  const [shops, setShops] = useState<Shop[]>([]);
  const [shopsLoaded, setShopsLoaded] = useState(false);
  const [courses, setCourses] = useState<Course[]>([]);
  const [phone, setPhone] = useState('');
  const [planDays, setPlanDays] = useState(30);
  const [shopId, setShopId] = useState<number | ''>('');
  const [courseId, setCourseId] = useState<number | ''>('');
  const [slotTime, setSlotTime] = useState('10:00');
  const [startDate, setStartDate] = useState(() => localDateStr(new Date(Date.now() + 86400000)));
  const [method, setMethod] = useState<'cash' | 'qr'>('cash');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    api.admin.getCustomers().then(r => setCustomers(r.data || [])).catch(() => undefined);
    api.packages.plans().then(r => {
      const available: PackagePlan[] = r.data || [];
      setPlans(available);
      setPlanDays(current => available.some(plan => plan.days === current) ? current : (available[0]?.days ?? current));
    }).catch(() => undefined);
    api.shops.getAll()
      .then(r => setShops(r.data || []))
      .catch(() => undefined)
      .finally(() => setShopsLoaded(true));
  }, []);

  useEffect(() => {
    if (!shopId) return;
    let active = true;
    api.shops.getCourses(Number(shopId), 'main')
      .then(r => {
        if (!active) return;
        const list: Course[] = (r.data || []).filter((c: Course) => c.durations?.some(d => d.duration === 60));
        setCourses(list);
        setCourseId(list[0]?.courseId ?? '');
      })
      .catch(() => { if (active) setCourses([]); });
    return () => { active = false; };
  }, [shopId]);

  const plan = plans.find(p => p.days === planDays);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!phone || !shopId || !courseId) return;
    setBusy(true); setError(''); setNotice('');
    try {
      await api.admin.createPackage({ phoneNumber: phone.replace(/[\s.-]/g, ''), shopId, courseId, planDays, slotTime, startDate, method });
      setNotice('Package created. Confirm the money when it arrives.');
      onCreated();
    } catch (cause) {
      if ((cause as { status?: number })?.status === 401) {
        localStorage.removeItem('access_token');
        localStorage.removeItem('user');
        setError('Your session expired. Sign in again.');
        router.replace('/login');
      } else setError(cause instanceof Error ? cause.message : 'Could not create the package. Please try again.');
    } finally { setBusy(false); }
  }

  return (
    <form onSubmit={submit} aria-label={t('Sell a package')} className="space-y-4">
      {error && <div role="alert" className="rounded-lg bg-booked-soft p-3 text-sm text-booked-deep">{t(error)}</div>}
      {notice && <div role="status" className="rounded-lg bg-free-soft p-3 text-sm text-espresso">{t(notice)}</div>}
      {!plans.length && <p className="text-sm text-ink-soft">{t('No active plans available.')}</p>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <label className="text-sm font-medium">{t('Customer phone number')}
          <input className={field} list="admin-package-customers" inputMode="tel" value={phone} onChange={e => setPhone(e.target.value)} required />
          <datalist id="admin-package-customers">
            {customers.map(c => <option key={c.customerId} value={c.phoneNumber}>{c.memberRank}</option>)}
          </datalist>
        </label>
        <label className="text-sm font-medium">{t('Plan')}
          <select className={field} value={planDays} onChange={e => setPlanDays(Number(e.target.value))}>
            {plans.map(p => <option key={p.days} value={p.days}>{t('{days} days', { days: p.days })} · {formatVnd(p.price, locale)}</option>)}
          </select>
        </label>
        <label className="text-sm font-medium">{t('Branch')}
          <select className={field} value={shopId} onChange={e => setShopId(e.target.value ? Number(e.target.value) : '')} required>
            <option value="">{t('Choose a branch')}</option>
            {shops.map(shop => <option key={shopKey(shop)} value={shopKey(shop)}>{shop.shopName}</option>)}
          </select>
          {shopsLoaded && shops.length === 0 && <span className="mt-1 block text-xs text-ink-soft">{t('No branches available.')}</span>}
        </label>
        <label className="text-sm font-medium">{t('Massage')}
          <select className={field} value={courseId} onChange={e => setCourseId(e.target.value ? Number(e.target.value) : '')} required>
            {courses.map(c => <option key={c.courseId} value={c.courseId}>{c.courseName}</option>)}
          </select>
        </label>
        <label className="text-sm font-medium">{t('Time each day')}<input className={field} type="time" value={slotTime} onChange={e => setSlotTime(e.target.value)} required /></label>
        <label className="text-sm font-medium">{t('Start date')}<input className={field} type="date" min={localDateStr()} value={startDate} onChange={e => setStartDate(e.target.value)} required /></label>
        <label className="text-sm font-medium">{t('Payment method')}
          <select className={field} value={method} onChange={e => setMethod(e.target.value as typeof method)}>
            <option value="cash">{t('Cash at the counter')}</option>
            <option value="qr">{t('Scan QR code')}</option>
          </select>
        </label>
      </div>
      <div className="flex justify-end"><button type="submit" disabled={busy || !phone || !shopId || !courseId || !plan}
          className="rounded-lg bg-bronze px-5 py-2.5 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50">
          {t('Sell package')}{plan ? ` · ${formatVnd(plan.price, locale)}` : ''}
        </button>
      </div>
    </form>
  );
}
