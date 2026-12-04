'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useLocale } from '@/contexts/LocaleContext';
import { api, clearCustomerBookingAccess, getCustomerBookingAccess } from '@/lib/api';
import { formatVnd } from '@/lib/money';
import { localDateStr } from '@/lib/dates';
import PackageCard from '@/components/PackageCard';
import type { Course, MembershipPackage, PackagePlan } from '@/types';

const field = 'w-full rounded-xl border border-line bg-white px-3 py-2.5 text-espresso';
const METHODS = [
  { value: 'cash', label: 'Cash at the counter' },
  { value: 'qr', label: 'Scan QR code' },
  { value: 'bank_transfer', label: 'Bank transfer' },
] as const;

type Shop = { shopId?: number; id?: number; name: string };
const shopKey = (shop: Shop) => (shop.shopId ?? shop.id) as number;

export default function PackagesPage() {
  const { locale, t } = useLocale();
  const [plans, setPlans] = useState<PackagePlan[]>([]);
  const [shops, setShops] = useState<Shop[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [packages, setPackages] = useState<MembershipPackage[]>([]);
  const [phone, setPhone] = useState<string | null>(null);
  const [selected, setSelected] = useState<number>(30);
  const [shopId, setShopId] = useState<number | ''>('');
  const [courseId, setCourseId] = useState<number | ''>('');
  const [slotTime, setSlotTime] = useState('10:00');
  const [startDate, setStartDate] = useState(() => localDateStr(new Date(Date.now() + 86400000)));
  const [method, setMethod] = useState<'cash' | 'qr' | 'bank_transfer'>('cash');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const money = (amount: number) => formatVnd(amount, locale);

  const expireAccess = useCallback(() => {
    clearCustomerBookingAccess();
    setPhone(null);
    setPackages([]);
    setError('Your booking access expired. Get another code to continue.');
  }, []);

  const loadPackages = useCallback(async (verifiedPhone: string) => {
    try { setPackages((await api.packages.list(verifiedPhone)).data || []); }
    catch (cause) {
      if ((cause as { status?: number })?.status === 401) expireAccess();
      else setError(cause instanceof Error ? cause.message : 'Could not load your packages.');
    }
  }, [expireAccess]);

  useEffect(() => {
    api.packages.plans().then(r => {
      const available: PackagePlan[] = r.data || [];
      setPlans(available);
      setSelected(current => available.some(plan => plan.days === current) ? current : (available[0]?.days ?? current));
    }).catch(() => setError('Could not load the packages.'));
    api.shops.getAll().then(r => setShops(r.data || [])).catch(() => undefined);
    const access = getCustomerBookingAccess();
    // Reading the verified phone from session storage is only possible in the browser.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (access) { setPhone(access.phone); void loadPackages(access.phone); }
  }, [loadPackages]);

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

  const plan = plans.find(p => p.days === selected);

  async function buy(event: React.FormEvent) {
    event.preventDefault();
    if (!phone || !shopId || !courseId) return;
    setBusy(true); setError('');
    try {
      await api.packages.create({ phoneNumber: phone, shopId, courseId, planDays: selected, slotTime, startDate, method });
      await loadPackages(phone);
    } catch (cause) {
      if ((cause as { status?: number })?.status === 401) expireAccess();
      else setError(cause instanceof Error ? cause.message : 'Could not create the package. Please try again.');
    } finally { setBusy(false); }
  }

  return (
    <div className="min-h-screen bg-cream py-10">
      <div className="container mx-auto max-w-4xl space-y-8 px-4">
        <header>
          <h1 className="font-display text-3xl font-semibold text-espresso">{t('Massage packages')}</h1>
          <p className="mt-2 text-ink-soft">{t('Book the same full-body massage every day at a fixed time, paid in advance at a member price.')}</p>
        </header>

        <section aria-label={t('Plans')} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {plans.map(p => <button key={p.days} type="button" onClick={() => setSelected(p.days)} aria-pressed={selected === p.days}
            className={`rounded-3xl border p-5 text-left shadow-sm transition ${selected === p.days ? 'border-bronze bg-bronze-soft' : 'border-line bg-ivory hover:border-bronze'}`}>
            <p className="font-display text-2xl font-semibold text-espresso">{t('{days} days', { days: p.days })}</p>
            {p.name && <p className="text-sm font-semibold text-espresso">{p.name}</p>}
            {p.description && <p className="text-xs text-ink-soft">{p.description}</p>}
            <p className="mt-1 text-sm font-semibold text-bronze-deep">−{p.discountPercent}%</p>
            <p className="mt-3 text-lg font-bold text-espresso">{money(p.price)}</p>
            <p className="text-xs text-ink-soft">{money(p.dayPrice)} / {t('day')} <s>{money(p.baseDayPrice)}</s></p>
            <p className="mt-2 text-sm text-espresso">+ {p.bonusTickets} {t('bonus tickets')}</p>
          </button>)}
        </section>

        {!phone && <p className="rounded-2xl border border-line bg-ivory p-5 text-sm text-ink-soft">
          {t('Verify your phone number to buy a package or manage yours.')}{' '}
          <Link href="/my-bookings" className="font-semibold text-bronze-deep underline underline-offset-4">{t('Verify on My Bookings')}</Link>
        </p>}

        {phone && plan && <form onSubmit={buy} className="space-y-4 rounded-3xl border border-line bg-ivory p-6 shadow-sm" aria-label={t('Buy a package')}>
          <h2 className="font-display text-xl font-semibold text-espresso">{t('Buy the {days}-day package', { days: plan.days })} · {money(plan.price)}</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="text-sm font-medium text-espresso">{t('Branch')}
              <select className={`${field} mt-1`} value={shopId} onChange={e => setShopId(e.target.value ? Number(e.target.value) : '')} required>
                <option value="">{t('Choose a branch')}</option>
                {shops.map(shop => <option key={shopKey(shop)} value={shopKey(shop)}>{shop.name}</option>)}
              </select>
            </label>
            <label className="text-sm font-medium text-espresso">{t('Massage')}
              <select className={`${field} mt-1`} value={courseId} onChange={e => setCourseId(e.target.value ? Number(e.target.value) : '')} required disabled={!courses.length}>
                {courses.map(course => <option key={course.courseId} value={course.courseId}>{course.courseName}</option>)}
              </select>
            </label>
            <label className="text-sm font-medium text-espresso">{t('Daily time')}
              <input className={`${field} mt-1`} type="time" value={slotTime} onChange={e => setSlotTime(e.target.value)} required />
            </label>
            <label className="text-sm font-medium text-espresso">{t('Start date')}
              <input className={`${field} mt-1`} type="date" min={localDateStr()} value={startDate} onChange={e => setStartDate(e.target.value)} required />
            </label>
          </div>
          <fieldset>
            <legend className="mb-2 text-sm font-semibold text-espresso">{t('Choose how to pay')}</legend>
            <div className="grid gap-2 sm:grid-cols-3">
              {METHODS.map(option => <label key={option.value} className={`flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-2.5 text-sm ${method === option.value ? 'border-bronze bg-bronze-soft' : 'border-line bg-white'}`}>
                <input type="radio" name="package-method" value={option.value} checked={method === option.value} onChange={() => setMethod(option.value)} />
                {t(option.label)}
              </label>)}
            </div>
          </fieldset>
          <p className="text-xs text-ink-soft">{t('Packages are prepaid. Member discounts do not stack with the package price.')}</p>
          <button type="submit" disabled={busy || !shopId || !courseId} className="rounded-full bg-bronze px-6 py-2.5 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50">{t(busy ? 'Working...' : 'Buy package')}</button>
        </form>}

        {error && <p role="alert" className="rounded-2xl border border-booked/30 bg-booked-soft p-3 text-sm text-booked-deep">{t(error)}</p>}

        {phone && packages.length > 0 && <section aria-label={t('Your packages')} className="space-y-4">
          <h2 className="font-display text-xl font-semibold text-espresso">{t('Your packages')}</h2>
          {packages.map(pkg => <PackageCard key={pkg.packageId} pkg={pkg} onChanged={() => void loadPackages(phone)} />)}
        </section>}
      </div>
    </div>
  );
}
