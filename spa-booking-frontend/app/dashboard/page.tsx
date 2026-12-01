'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useCallback, useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { api } from '@/lib/api';
import { bookableCourses, bookableOptions } from '@/lib/course-options';
import { localDateStr } from '@/lib/dates';
import type { Course, CourseDuration, Shop } from '@/types';
import TherapistGantt from '@/components/TherapistGantt';

interface RecentBooking {
  shopId: number;
  date: string;
  startTime: string;
  duration: number;
}

const controlClass = 'h-9 w-full min-w-0 rounded-md border border-line bg-white px-3 text-sm text-basalt focus-visible:outline-celadon';
const fieldClass = 'grid min-w-0 grid-cols-[5.5rem_minmax(0,1fr)] items-center gap-2 sm:grid-cols-[5rem_minmax(0,1fr)]';

function readRecent(): RecentBooking[] {
  if (typeof window === 'undefined') return [];
  try { return JSON.parse(localStorage.getItem('recentBookings') || '[]'); }
  catch { return []; }
}

function fmtDate(d: Date, locale: string): string {
  return d.toLocaleDateString(locale === 'vi' ? 'vi-VN' : 'en-US', { year: 'numeric', month: 'numeric', day: 'numeric' });
}

function daysInMonth(y: number, m: number): number {
  return new Date(y, m + 1, 0).getDate();
}

export default function DashboardPage() {
  const { locale, t } = useLocale();
  const router = useRouter();
  const [date, setDate] = useState(new Date());
  const [shops, setShops] = useState<Shop[]>([]);
  const [shopLoading, setShopLoading] = useState(true);
  const [shopId, setShopId] = useState<number | null>(null);
  const [showCal, setShowCal] = useState(false);
  const [calMonth, setCalMonth] = useState(date.getMonth());
  const [calYear, setCalYear] = useState(date.getFullYear());
  const [recentBookings] = useState<RecentBooking[]>(() => readRecent());
  const [courses, setCourses] = useState<Course[]>([]);
  const [catalogShopId, setCatalogShopId] = useState<number | null>(null);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [courseId, setCourseId] = useState(0);
  const [courseOption, setCourseOption] = useState<CourseDuration | null>(null);
  const [addons, setAddons] = useState<Record<number, CourseDuration>>({});
  const [profile, setProfile] = useState<{ therapistId: number; name: string; shopId: number; courseIds: number[] } | null>(null);
  const [profileError, setProfileError] = useState('');
  const [profileReloadKey, setProfileReloadKey] = useState(0);
  const initializedProfile = useRef<number | null>(null);
  const [catalogError, setCatalogError] = useState('');
  const [catalogReloadKey, setCatalogReloadKey] = useState(0);
  const [people, setPeople] = useState(1);
  const [preference, setPreference] = useState<'any' | 'Female' | 'Male' | 'specific'>('any');
  const [shopError, setShopError] = useState('');
  const [shopReloadKey, setShopReloadKey] = useState(0);

  useEffect(() => {
    setCalMonth(date.getMonth());
    setCalYear(date.getFullYear());
  }, [date]);

  useEffect(() => {
    const requested = Number(new URLSearchParams(window.location.search).get('therapistId'));
    if (!Number.isInteger(requested) || requested <= 0) return;
    setProfileError('');
    api.therapists.getProfile(requested).then(result => {
      const data = result.data || result;
      setProfile(data);
      setShopId(data.shopId);
      setPreference('specific');
    }).catch(() => setProfileError('Could not load this therapist profile.'));
  }, [profileReloadKey]);

  useEffect(() => {
    setShopLoading(true);
    api.shops.getAll().then(d => {
      const list = Array.isArray(d) ? d : d.data || [];
      setShops(list);
      setShopError('');
      const requestedId = Number(new URLSearchParams(window.location.search).get('shopId'));
      if (list.length > 0) setShopId(prev => prev ?? (list.some((shop: Shop) => shop.shopId === requestedId) ? requestedId : list[0].shopId));
    }).catch(() => setShopError('Could not load shops.'))
      .finally(() => setShopLoading(false));
  }, [shopReloadKey]);

  useEffect(() => {
    if (!shopId) return;
    let active = true;
    setCourses([]);
    setCatalogShopId(null);
    setCourseId(0);
    setCourseOption(null);
    setAddons({});
    setCatalogError('');
    setCatalogLoading(true);
    api.shops.getCourses(shopId).then(result => {
      if (!active) return;
      const list = bookableCourses((result.data || result) as Course[]);
      setCourses(list);
      setCatalogShopId(shopId);
      const main = list.find(item => item.courseType === 'main');
      setCourseId(main?.courseId || 0);
      setCourseOption(main ? (bookableOptions(main).find(option => option.duration === 60) || bookableOptions(main)[0]) : null);
    }).catch(() => { if (active) setCatalogError('Could not load bookable durations for this shop.'); })
      .finally(() => { if (active) setCatalogLoading(false); });
    return () => { active = false; };
  }, [shopId, catalogReloadKey]);

  useEffect(() => {
    if (!profile || profile.shopId !== shopId || !courses.length || initializedProfile.current === profile.therapistId) return;
    initializedProfile.current = profile.therapistId;
    if (profile.courseIds.includes(courseId)) return;
    const main = courses.find(item => item.courseType === 'main' && profile.courseIds.includes(item.courseId));
    setCourseId(main?.courseId || 0);
    setCourseOption(main ? bookableOptions(main)[0] : null);
  }, [profile, shopId, courses, courseId]);

  const selectedCourse = catalogShopId === shopId ? courses.find(item => item.courseId === courseId) : undefined;
  const chosen = [
    ...(selectedCourse && courseOption ? [{ courseId, duration: courseOption.duration, price: courseOption.price }] : []),
    ...Object.entries(addons).map(([id, option]) => ({ courseId: Number(id), duration: option.duration, price: option.price })),
  ];
  const duration = chosen.reduce((sum, item) => sum + item.duration, 0);
  const selectedAddonNames = courses.filter(course => addons[course.courseId]).map(course => course.courseName);
  const addonSummary = selectedAddonNames.length ? selectedAddonNames.join(', ') : t('None');
  const incompatible = !!profile && preference === 'specific' && profile.shopId === shopId && chosen.some(item => !profile.courseIds.includes(item.courseId));
  const groupProfileConflict = !!profile && preference === 'specific' && people > 1;
  const branchProfileConflict = !!profile && preference === 'specific' && profile.shopId !== shopId;
  const therapistMode = people === 1 && preference === 'specific';

  const prevDay = useCallback(() => { setDate(d => { const n = new Date(d); n.setDate(n.getDate() - 1); return localDateStr(n) < localDateStr() ? d : n; }); setShowCal(false); }, []);
  const nextDay = useCallback(() => { setDate(d => { const n = new Date(d); n.setDate(n.getDate() + 1); return n; }); setShowCal(false); }, []);

  const handleSlotClick = useCallback((time: string, therapistId: number) => {
    const dateStr = localDateStr(date);
    const params = new URLSearchParams({
      shopId: String(shopId),
      date: dateStr,
      time,
      duration: String(duration),
      people: String(people),
      selectedCourses: JSON.stringify(chosen),
    });
    if (people === 1 && preference === 'specific' && (profile?.therapistId || therapistId)) params.set('therapistId', String(profile?.therapistId || therapistId));
    if (people === 1 && (preference === 'Female' || preference === 'Male')) params.set('therapistGender', preference);
    router.push(`/reservation?${params.toString()}`);
  }, [date, duration, people, preference, shopId, router, chosen, profile]);

  const calDays = useCallback(() => {
    const dim = daysInMonth(calYear, calMonth);
    const firstDay = new Date(calYear, calMonth, 1).getDay();
    const cells: (number | null)[] = Array(firstDay).fill(null);
    for (let d = 1; d <= dim; d++) cells.push(d);
    return cells;
  }, [calMonth, calYear]);

  const todayStr = localDateStr();
  const dateStr = localDateStr(date);

  return (
    <div className="bg-mist">
      <div className="relative z-20 shrink-0 border-b border-line bg-linen px-3 py-2 sm:px-4">
        <div className="space-y-2">
          <div data-testid="booking-row-branch-date" className="grid gap-2 sm:grid-cols-2 sm:gap-x-5">
            <label className={fieldClass}>
              <span className="text-xs font-semibold text-ink-soft">{t('Branch')}</span>
              <select aria-label={t('Branch')} value={shopId ?? ''} onChange={event => setShopId(Number(event.target.value))} className={controlClass}>
                {!shops.length && <option value="">{t(shopLoading ? 'Loading branches...' : 'No branches available')}</option>}
                {shops.map(shop => <option key={shop.shopId} value={shop.shopId}>{shop.shopName}</option>)}
              </select>
            </label>
            <div className={fieldClass}>
              <span className="text-xs font-semibold text-ink-soft">{t('Date')}</span>
              <div className="flex min-w-0 items-center gap-1">
                <button type="button" onClick={prevDay} disabled={dateStr <= todayStr} aria-label={t('Previous day')}
                  className="flex h-9 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-white text-basalt disabled:opacity-40">&larr;</button>
                <div className="relative min-w-0 flex-1">
                  <button type="button" onClick={() => setShowCal(value => !value)} aria-label={t('Choose booking date')}
                    className={`${controlClass} flex items-center justify-between gap-2 text-left font-semibold`}>
                    <span className="truncate">{fmtDate(date, locale)}</span><span aria-hidden="true" className="text-ink-soft">⌄</span>
                  </button>
                  {showCal && (
                    <div className="absolute top-full left-0 mt-1 bg-white border border-gray-200 rounded-lg shadow-lg z-50 p-3 w-64">
                      <div className="flex items-center justify-between mb-2">
                        <button onClick={() => { if (calMonth === 0) { setCalMonth(11); setCalYear(y => y - 1); } else setCalMonth(m => m - 1); }}
                          className="p-1 hover:bg-gray-100 rounded text-xs text-gray-600">&larr;</button>
                        <span className="text-xs font-semibold text-gray-800">{new Date(calYear, calMonth).toLocaleDateString(locale === 'vi' ? 'vi-VN' : 'en-US', { month: 'long', year: 'numeric' })}</span>
                        <button onClick={() => { if (calMonth === 11) { setCalMonth(0); setCalYear(y => y + 1); } else setCalMonth(m => m + 1); }}
                          className="p-1 hover:bg-gray-100 rounded text-xs text-gray-600">&rarr;</button>
                      </div>
                      <div className="grid grid-cols-7 gap-0 text-center text-[10px] mb-1">
                        {(locale === 'vi' ? ['CN','T2','T3','T4','T5','T6','T7'] : ['Su','Mo','Tu','We','Th','Fr','Sa']).map(d => <span key={d} className="text-gray-500 py-1">{d}</span>)}
                      </div>
                      <div className="grid grid-cols-7 gap-0 text-center text-[10px]">
                        {calDays().map((day, i) => {
                          const sel = day === date.getDate() && calMonth === date.getMonth() && calYear === date.getFullYear();
                          const cellDate = day ? localDateStr(new Date(calYear, calMonth, day)) : '';
                          return (
                            <button key={i} onClick={() => { if (day && cellDate >= todayStr) { setDate(new Date(calYear, calMonth, day)); setShowCal(false); } }}
                              className={`py-1 rounded ${day ? (sel ? 'bg-[#1F2B2A] text-white' : cellDate === todayStr ? 'bg-gray-200 text-gray-900 font-bold' : 'text-gray-700 hover:bg-gray-100') : ''}`}
                              disabled={!day || cellDate < todayStr}>{day || ''}</button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
                <button type="button" onClick={nextDay} aria-label={t('Next day')}
                  className="flex h-9 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-white text-basalt">&rarr;</button>
              </div>
            </div>
          </div>

          <div data-testid="booking-row-service-duration" className="grid gap-2 sm:grid-cols-2 sm:gap-x-5">
            <label className={fieldClass}>
              <span className="text-xs font-semibold text-ink-soft">{t('Service')}</span>
              <select aria-label={t('Service')} value={courseId} onChange={event => {
                const next = courses.find(item => item.courseId === Number(event.target.value));
                setCourseId(next?.courseId || 0);
                setCourseOption(next ? bookableOptions(next)[0] : null);
              }} className={controlClass}>
                {courses.filter(course => course.courseType === 'main' && (!profile || !therapistMode || profile.shopId !== shopId || profile.courseIds.includes(course.courseId)))
                  .map(course => <option key={course.courseId} value={course.courseId}>{course.courseName}</option>)}
              </select>
            </label>
            <label className={fieldClass}>
              <span className="text-xs font-semibold text-ink-soft">{t('Duration')}</span>
              <select aria-label={t('Duration')} value={courseOption ? `${courseOption.duration}:${courseOption.price}` : ''}
                onChange={event => setCourseOption(selectedCourse ? bookableOptions(selectedCourse).find(option => `${option.duration}:${option.price}` === event.target.value) || null : null)}
                className={controlClass}>
                {selectedCourse && bookableOptions(selectedCourse).map(option => <option key={`${option.duration}:${option.price}`} value={`${option.duration}:${option.price}`}>
                  {option.duration} {t('min')} · {option.price.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US')} VND
                </option>)}
              </select>
            </label>
          </div>

          <div data-testid="booking-row-addons-guests" className="grid gap-2 sm:grid-cols-2 sm:gap-x-5">
            <div className={fieldClass}>
              <span className="text-xs font-semibold text-ink-soft">{t('Add-ons')}</span>
              <details className="group relative min-w-0">
                <summary aria-label={t('Add-ons')} className={`${controlClass} flex cursor-pointer list-none items-center justify-between gap-2 [&::-webkit-details-marker]:hidden`}>
                  <span className="truncate">{addonSummary}</span><span aria-hidden="true" className="text-ink-soft">⌄</span>
                </summary>
                <div className="absolute left-0 top-full z-40 mt-1 max-h-64 w-full overflow-y-auto rounded-lg border border-line bg-white p-2 shadow-lg">
                  {courses.filter(course => course.courseType === 'addon').length === 0 && <p className="px-2 py-1 text-sm text-ink-soft">{t('No add-ons at this branch')}</p>}
                  {courses.filter(course => course.courseType === 'addon').map(course => <div key={course.courseId} className="space-y-1 rounded px-2 py-1.5 hover:bg-mist">
                    <label className="flex cursor-pointer items-center gap-2 text-sm text-basalt">
                      <input type="checkbox" checked={!!addons[course.courseId]} onChange={event => setAddons(current => {
                        const next = { ...current };
                        if (event.target.checked) next[course.courseId] = bookableOptions(course)[0];
                        else delete next[course.courseId];
                        return next;
                      })} /> {course.courseName}
                    </label>
                    {addons[course.courseId] && bookableOptions(course).length > 1 && <select aria-label={`${course.courseName} duration`}
                      value={`${addons[course.courseId].duration}:${addons[course.courseId].price}`}
                      onChange={event => setAddons(current => ({ ...current, [course.courseId]: bookableOptions(course).find(option => `${option.duration}:${option.price}` === event.target.value)! }))}
                      className={`${controlClass} h-8`}>
                      {bookableOptions(course).map(option => <option key={`${option.duration}:${option.price}`} value={`${option.duration}:${option.price}`}>
                        {option.duration} {t('min')} · {option.price.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US')} VND
                      </option>)}
                    </select>}
                  </div>)}
                </div>
              </details>
            </div>
            <label className={fieldClass}>
              <span className="text-xs font-semibold text-ink-soft">{t('Guests')}</span>
              <select aria-label={t('Guests')} value={people} onChange={event => { const count = Number(event.target.value); setPeople(count); if (count > 1 && !profile) setPreference('any'); }} className={controlClass}>
                {[1, 2, 3].map(count => <option key={count} value={count}>{count} {t(count > 1 ? 'people' : 'person')}</option>)}
              </select>
            </label>
          </div>

          <div data-testid="booking-row-therapist" className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-2">
            <span className="w-[5.5rem] text-xs font-semibold text-ink-soft sm:w-20">{t('Therapist')}</span>
            <fieldset className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-basalt">
              <legend className="sr-only">{t('Therapist preference')}</legend>
              <label className="flex cursor-pointer items-center gap-1.5"><input type="radio" name="therapist-preference" checked={!therapistMode && !groupProfileConflict}
                onChange={() => { setPreference('any'); setProfile(null); }} />{t('Any qualified therapist')}</label>
              <label className="flex cursor-pointer items-center gap-1.5"><input type="radio" name="therapist-preference" checked={therapistMode || groupProfileConflict}
                disabled={people > 1} onChange={() => setPreference('specific')} />{t('Choose someone')}</label>
            </fieldset>
            {people === 1 && !therapistMode && <select aria-label={t('Gender preference')} value={preference} onChange={event => setPreference(event.target.value as typeof preference)}
              className="h-8 rounded-md border border-line bg-white px-2 text-xs text-basalt">
              <option value="any">{t('All genders')}</option><option value="Female">{t('Female therapist')}</option><option value="Male">{t('Male therapist')}</option>
            </select>}
            <span className="ml-auto text-xs font-semibold tabular-nums text-celadon-deep">{t('Total duration')}: {duration} {t('min')}</span>
          </div>
        </div>
        {(shopError || profileError || catalogError) && <p role="alert" className="mt-2 text-xs text-red-700">
          {t(shopError || profileError || catalogError)} <button type="button" onClick={() => {
            if (shopError) setShopReloadKey(value => value + 1);
            if (profileError) setProfileReloadKey(value => value + 1);
            if (catalogError) setCatalogReloadKey(value => value + 1);
          }} className="underline">{t('Try again')}</button>
        </p>}
        {!catalogError && shopId && catalogShopId === shopId && !selectedCourse && !catalogLoading && <p className="mt-2 text-xs text-ink-soft">{t('No bookable courses available')}</p>}
      </div>
      <div className="h-0.5 bg-basalt" />

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-line bg-white px-3 py-1.5 text-[11px] text-ink-soft sm:px-4">
        <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-sm bg-green-100 border border-green-300" /> {t("Available")}</span>
        <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-sm bg-white border border-gray-300" /> {t("Unavailable")}</span>
        <span className="sm:ml-auto">{t(therapistMode ? 'Click a therapist’s green cell to book' : 'Click a green time to book')}</span>
      </div>

      <div className="min-w-0 bg-linen">
        {incompatible && <div role="alert" className="bg-amber-50 px-4 py-2 text-sm text-amber-900">
          {t('This therapist is not qualified for the selected course or add-on.')} <button type="button" className="underline" onClick={() => { setProfile(null); setPreference('specific'); }}>{t('View other qualified therapists')}</button>
        </div>}
        {groupProfileConflict && <div role="alert" className="bg-amber-50 px-4 py-2 text-sm text-amber-900">
          {t('A specific therapist can only be selected for one guest.')} <button type="button" className="underline" onClick={() => { setProfile(null); setPreference('any'); }}>{t('Use any qualified therapists for this group')}</button>
        </div>}
        {branchProfileConflict && <div role="alert" className="bg-amber-50 px-4 py-2 text-sm text-amber-900">
          {t('This therapist works at another branch.')} <button type="button" className="underline" onClick={() => { setProfile(null); setPreference('specific'); }}>{t('View other qualified therapists')}</button>
        </div>}
        {shopId && catalogShopId === shopId && selectedCourse && courseOption && duration > 0 && !incompatible && !groupProfileConflict && !branchProfileConflict ? (
          <TherapistGantt
            shopId={shopId}
            date={dateStr}
            duration={duration}
            courseIds={chosen.map(item => item.courseId)}
            specificTherapistId={preference === 'specific' ? profile?.therapistId : undefined}
            numberOfPeople={people}
            gender={people === 1 && (preference === 'Female' || preference === 'Male') ? preference : undefined}
            selectionMode={people > 1 || preference !== 'specific' ? 'capacity' : 'therapist'}
            onSelectSlot={handleSlotClick}
          />
        ) : (
          !incompatible && !groupProfileConflict && !branchProfileConflict && <div className="py-5 text-center text-sm text-ink-soft">{t(shopLoading ? 'Loading branches...' : shopId && (catalogLoading || catalogShopId !== shopId) ? 'Loading courses...' : 'Select a shop with bookable services.')}</div>
        )}
      </div>
    </div>
  );
}
