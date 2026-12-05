'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useLocale } from '@/contexts/LocaleContext';
import { api, clearCustomerBookingAccess, getCustomerBookingAccess } from '@/lib/api';
import { formatVnd } from '@/lib/money';
import { formatLocalDate, localDateStr } from '@/lib/dates';
import PackageCard from '@/components/PackageCard';
import type { Course, MembershipPackage, PackagePlan, WeeklySchedulePreview } from '@/types';

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'] as const;
const field = 'w-full rounded-xl border border-line bg-white px-3 py-2.5 text-espresso';
const METHODS = [
  { value: 'cash', label: 'Cash at the counter' },
  { value: 'qr', label: 'Scan QR code' },
] as const;

type Shop = { shopId?: number; id?: number; shopName: string };
const shopKey = (shop: Shop) => (shop.shopId ?? shop.id) as number;

export default function PackagesPage() {
  const router = useRouter();
  const { locale, t } = useLocale();
  const [plans, setPlans] = useState<PackagePlan[]>([]);
  const [shops, setShops] = useState<Shop[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [packages, setPackages] = useState<MembershipPackage[]>([]);
  const [phone, setPhone] = useState<string | null>(null);
  const [selectedPlanKey, setSelectedPlanKey] = useState<number>(0);
  const [shopId, setShopId] = useState<number | ''>('');
  const [courseId, setCourseId] = useState<number | ''>('');
  const [slotTime, setSlotTime] = useState('14:00');
  const [startDate, setStartDate] = useState(() => localDateStr(new Date(Date.now() + 86400000)));
  const [weekday, setWeekday] = useState<number>(() => {
    const d = new Date(Date.now() + 86400000);
    return (d.getDay() + 6) % 7;
  });
  const [method, setMethod] = useState<'cash' | 'qr'>('cash');
  const [preview, setPreview] = useState<WeeklySchedulePreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState('');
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
      setSelectedPlanKey(current => {
        if (available.some(p => (p.planId ?? p.days) === current)) return current;
        return available[0]?.planId ?? available[0]?.days ?? 0;
      });
    }).catch(() => setError('Could not load the packages.'));
    api.shops.getAll().then(r => setShops(r.data || [])).catch(() => undefined);
    const access = getCustomerBookingAccess();
    // Reading the verified phone from session storage is only possible in the browser.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (access) { setPhone(access.phone); void loadPackages(access.phone); }
  }, [loadPackages]);

  const plan = plans.find(p => (p.planId ?? p.days) === selectedPlanKey);
  const isWeekly = plan?.packageType === 'weekly';
  const requiredDuration = plan?.serviceDuration || 60;

  useEffect(() => {
    if (!shopId) return;
    let active = true;
    api.shops.getCourses(Number(shopId), 'main')
      .then(r => {
        if (!active) return;
        const list: Course[] = (r.data || []).filter((c: Course) => c.durations?.some(d => d.duration === requiredDuration));
        setCourses(list);
        setCourseId(current => list.some(c => c.courseId === current) ? current : (list[0]?.courseId ?? ''));
      })
      .catch(() => { if (active) setCourses([]); });
    return () => { active = false; };
  }, [shopId, requiredDuration]);

  useEffect(() => {
    const effectiveShopId = shopId ? Number(shopId) : (plan?.shopId ?? undefined);
    const effectiveCourseId = courseId ? Number(courseId) : (plan?.courseId ?? undefined);
    if (!isWeekly || !plan?.planId || !startDate || !effectiveShopId || !effectiveCourseId || !slotTime) {
      setPreview(null);
      setPreviewError('');
      return;
    }
    let active = true;
    setPreviewLoading(true);
    setPreviewError('');
    api.packages.previewWeekly(plan.planId, {
      startDate,
      shopId: effectiveShopId,
      courseId: effectiveCourseId,
      slotTime,
      weekday,
      phone: phone || undefined,
    })
      .then(r => {
        if (!active) return;
        setPreview(r.data || null);
      })
      .catch(cause => {
        if (!active) return;
        setPreview(null);
        setPreviewError(cause instanceof Error ? cause.message : 'Could not check schedule availability.');
      })
      .finally(() => { if (active) setPreviewLoading(false); });
    return () => { active = false; };
  }, [isWeekly, plan?.planId, plan?.shopId, plan?.courseId, startDate, shopId, courseId, slotTime, weekday, phone]);

  async function buy(event: React.FormEvent) {
    event.preventDefault();
    const effectiveShopId = shopId ? Number(shopId) : plan?.shopId;
    const effectiveCourseId = courseId ? Number(courseId) : plan?.courseId;
    if (!phone || !plan || !effectiveShopId || !effectiveCourseId) return;
    if (isWeekly && !preview?.allAvailable) return;
    setBusy(true); setError('');
    try {
      const payload = isWeekly
        ? {
            phoneNumber: phone,
            planId: plan.planId,
            shopId: effectiveShopId,
            courseId: effectiveCourseId,
            fixedWeekday: weekday,
            slotTime,
            startDate,
            method,
          }
        : {
            phoneNumber: phone,
            shopId: effectiveShopId,
            courseId: effectiveCourseId,
            planId: plan.planId,
            planDays: plan.days,
            slotTime,
            startDate,
            method,
          };
      const created = await api.packages.create(payload);
      const createdId = created?.data?.packageId;
      if (method === 'qr' && createdId) {
        router.push(`/packages/${createdId}/pay`);
        return;
      }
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
          {plans.map(p => {
            const key = p.planId ?? p.days;
            return <button key={key} type="button" onClick={() => setSelectedPlanKey(key)} aria-pressed={selectedPlanKey === key}
              className={`rounded-3xl border p-5 text-left shadow-sm transition ${selectedPlanKey === key ? 'border-bronze bg-bronze-soft' : 'border-line bg-ivory hover:border-bronze'}`}>
              <p className="font-display text-2xl font-semibold text-espresso">
                {p.packageType === 'weekly' && p.durationValue && p.durationUnit
                  ? `${p.durationValue} ${t(p.durationUnit)}`
                  : t('{days} days', { days: p.days })}
              </p>
              {p.name && <p className="text-sm font-semibold text-espresso">{p.name}</p>}
              {p.description && <p className="text-xs text-ink-soft">{p.description}</p>}
              {p.packageType === 'weekly' && p.fixedWeekday != null && p.fixedTime ? (
                <p className="mt-1 text-xs font-semibold text-bronze-deep">
                  {t('Every {weekday} at {time}', { weekday: t(WEEKDAYS[p.fixedWeekday]), time: p.fixedTime })}
                </p>
              ) : (
                <p className="mt-1 text-sm font-semibold text-bronze-deep">−{p.discountPercent}%</p>
              )}
              <p className="mt-3 text-lg font-bold text-espresso">{money(p.price)}</p>
              {p.packageType === 'weekly' ? (
                <p className="text-xs text-ink-soft">{t('Every week')} · {p.serviceDuration || 60} {t('min')}</p>
              ) : (
                <>
                  <p className="text-xs text-ink-soft">{money(p.dayPrice)} / {t('day')} <s>{money(p.baseDayPrice)}</s></p>
                  <p className="mt-2 text-sm text-espresso">+ {p.bonusTickets} {t('bonus tickets')}</p>
                </>
              )}
            </button>;
          })}
        </section>

        {!phone && <p className="rounded-2xl border border-line bg-ivory p-5 text-sm text-ink-soft">
          {t('Verify your phone number to buy a package or manage yours.')}{' '}
          <Link href="/my-bookings" className="font-semibold text-bronze-deep underline underline-offset-4">{t('Verify on My Bookings')}</Link>
        </p>}

        {phone && plan && <form onSubmit={buy} className="space-y-4 rounded-3xl border border-line bg-ivory p-6 shadow-sm" aria-label={t('Buy a package')}>
          <div className="rounded-2xl border border-line bg-cream p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h2 className="font-display text-xl font-semibold text-espresso">{plan.name || t('{days}-day package', { days: plan.days })}</h2>
                {plan.description && <p className="mt-1 text-sm text-ink-soft">{plan.description}</p>}
              </div>
              <p className="text-lg font-bold text-espresso">{money(plan.price)}</p>
            </div>
            <div className="mt-2 flex flex-wrap gap-4 text-xs text-ink-soft">
              <span>{t('Validity')}: <strong className="text-espresso">
                {isWeekly && plan.durationValue && plan.durationUnit
                  ? `${plan.durationValue} ${t(plan.durationUnit)}`
                  : t('{days} days', { days: plan.days })}
              </strong></span>
              {isWeekly ? (
                <>
                  <span>{t('Weekly schedule')}: <strong className="text-espresso">{t('Every {weekday} at {time}', { weekday: t(WEEKDAYS[weekday]), time: slotTime })}</strong></span>
                  <span>{t('Service duration')}: <strong className="text-espresso">{requiredDuration} {t('min')}</strong></span>
                </>
              ) : (
                <span>{t('Total sessions')}: <strong className="text-espresso">{plan.days} (+{plan.bonusTickets})</strong></span>
              )}
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="text-sm font-medium text-espresso">{t('Branch')}
              <select className={`${field} mt-1`} value={shopId} onChange={e => setShopId(e.target.value ? Number(e.target.value) : '')} required>
                <option value="">{t('Choose a branch')}</option>
                {shops.map(shop => <option key={shopKey(shop)} value={shopKey(shop)}>{shop.shopName}</option>)}
              </select>
            </label>
            <label className="text-sm font-medium text-espresso">{t('Massage')}
              <select className={`${field} mt-1`} value={courseId} onChange={e => setCourseId(e.target.value ? Number(e.target.value) : '')} required disabled={!courses.length}>
                {courses.map(course => <option key={course.courseId} value={course.courseId}>{course.courseName}</option>)}
              </select>
            </label>
            {isWeekly && (
              <label className="text-sm font-medium text-espresso">{t('Preferred weekday')}
                <select className={`${field} mt-1`} value={weekday} onChange={e => setWeekday(Number(e.target.value))}>
                  {WEEKDAYS.map((dayName, idx) => <option key={dayName} value={idx}>{t(dayName)}</option>)}
                </select>
              </label>
            )}
            <label className="text-sm font-medium text-espresso">{t('Start date')}
              <input className={`${field} mt-1`} type="date" min={localDateStr()} value={startDate} onChange={e => setStartDate(e.target.value)} required />
              {isWeekly && (
                <span className="mt-1 block text-xs text-ink-soft">{t('Must fall on {weekday}', { weekday: t(WEEKDAYS[weekday]) })}</span>
              )}
            </label>
            <label className="text-sm font-medium text-espresso">{t(isWeekly ? 'Preferred time' : 'Daily time')}
              <input className={`${field} mt-1`} type="time" value={slotTime} onChange={e => setSlotTime(e.target.value)} required />
            </label>
          </div>
          {isWeekly && (
            <div className="space-y-3">
              {previewLoading && <p className="text-sm text-ink-soft">{t('Checking schedule availability...')}</p>}
              {previewError && <p role="alert" className="rounded-xl border border-booked/30 bg-booked-soft p-3 text-sm text-booked-deep">{t(previewError)}</p>}
              {preview && (
                <div className="rounded-2xl border border-line bg-white p-4 space-y-3" data-testid="weekly-schedule-preview">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                    <span className="font-semibold text-espresso">
                      {t('{count} sessions', { count: preview.totalSessions })} · {formatLocalDate(preview.startDate, locale)} → {formatLocalDate(preview.endDate, locale)}
                    </span>
                    <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${preview.allAvailable ? 'bg-free-soft text-free' : 'bg-booked-soft text-booked-deep'}`}>
                      {t(preview.allAvailable ? 'All dates available' : 'Some dates unavailable')}
                    </span>
                  </div>
                  <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 text-xs">
                    {preview.occurrences.map(occ => (
                      <li key={occ.date} className={`flex items-center justify-between rounded-lg border px-3 py-2 ${occ.available ? 'border-line bg-cream' : 'border-booked/40 bg-booked-soft text-booked-deep'}`}>
                        <span className="font-medium">{formatLocalDate(occ.date, locale)} · {occ.time}</span>
                        <span>{occ.available ? t('Available') : (occ.reason ? t(occ.reason) : t('Unavailable'))}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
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
          <button type="submit" disabled={busy || (isWeekly ? !preview?.allAvailable : (!shopId || !courseId))} className="rounded-full bg-bronze px-6 py-2.5 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50">{t(busy ? 'Working...' : 'Buy package')}</button>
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
