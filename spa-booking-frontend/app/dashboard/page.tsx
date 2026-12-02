'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useCallback, useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { api } from '@/lib/api';
import { bookableCourses, bookableOptions } from '@/lib/course-options';
import { localDateStr } from '@/lib/dates';
import type { Course, CourseDuration, Shop } from '@/types';
import TherapistGantt from '@/components/TherapistGantt';
import ScheduleLegend from '@/components/ScheduleLegend';

interface RecentBooking {
  shopId: number;
  date: string;
  startTime: string;
  duration: number;
}

const controlClass = 'h-9 w-full min-w-0 rounded-md border border-line bg-white px-3 text-sm text-espresso focus-visible:outline-bronze';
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
  const [peopleText, setPeopleText] = useState('1');
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [selectedBedIds, setSelectedBedIds] = useState<number[]>([]);
  const [remainingGuests, setRemainingGuests] = useState(0);
  const parsedPeople = Number.parseInt(peopleText, 10);
  const peopleInvalid = !/^[1-9]\d{0,2}$/.test(peopleText.trim());
  const people = peopleInvalid ? 1 : parsedPeople;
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
      setSelectedIds([data.therapistId]);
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
  const branchProfileConflict = !!profile && preference === 'specific' && profile.shopId !== shopId;
  const therapistMode = preference === 'specific';
  const bedLimit = shops.find(shop => shop.shopId === shopId)?.bedCount || 0;
  const overBedLimit = bedLimit > 0 && people > bedLimit;

  const prevDay = useCallback(() => { setDate(d => { const n = new Date(d); n.setDate(n.getDate() - 1); return localDateStr(n) < localDateStr() ? d : n; }); setShowCal(false); }, []);
  const nextDay = useCallback(() => { setDate(d => { const n = new Date(d); n.setDate(n.getDate() + 1); return n; }); setShowCal(false); }, []);

  const handleSlotClick = useCallback((time: string, therapistId: number, bedIds?: number[]) => {
    const dateStr = localDateStr(date);
    const params = new URLSearchParams({
      shopId: String(shopId),
      date: dateStr,
      time,
      duration: String(duration),
      people: String(people),
      selectedCourses: JSON.stringify(chosen),
    });
    if (preference === 'specific') {
      const ids = selectedIds.length ? selectedIds : therapistId ? [therapistId] : [];
      if (people === 1 && ids[0]) params.set('therapistId', String(ids[0]));
      else if (people > 1 && ids.length) params.set('therapistIds', ids.slice(0, people).join(','));
    }
    if (bedIds?.length) params.set('bedIds', bedIds.slice(0, people).join(','));
    if (remainingGuests > 0) params.set('remaining', String(remainingGuests));
    if (people === 1 && (preference === 'Female' || preference === 'Male')) params.set('therapistGender', preference);
    router.push(`/reservation?${params.toString()}`);
  }, [date, duration, people, preference, shopId, router, chosen, selectedIds, remainingGuests]);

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
    <div className="bg-cream">
      <div className="relative z-20 shrink-0 border-b border-line bg-ivory px-3 py-2 sm:px-4">
        <div className="space-y-2">
          <div data-testid="booking-row-branch-date" className="grid gap-2 sm:grid-cols-2 sm:gap-x-5">
            <label className={fieldClass}>
              <span className="text-xs font-semibold text-ink-soft">{t('Branch')}</span>
              <select aria-label={t('Branch')} value={shopId ?? ''} onChange={event => { setShopId(Number(event.target.value)); setSelectedIds([]); setSelectedBedIds([]); setRemainingGuests(0); }} className={controlClass}>
                {!shops.length && <option value="">{t(shopLoading ? 'Loading branches...' : 'No branches available')}</option>}
                {shops.map(shop => <option key={shop.shopId} value={shop.shopId}>{shop.shopName}</option>)}
              </select>
            </label>
            <div className={fieldClass}>
              <span className="text-xs font-semibold text-ink-soft">{t('Date')}</span>
              <div className="flex min-w-0 items-center gap-1">
                <button type="button" onClick={prevDay} disabled={dateStr <= todayStr} aria-label={t('Previous day')}
                  className="flex h-9 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-white text-espresso disabled:opacity-40">&larr;</button>
                <div className="relative min-w-0 flex-1">
                  <button type="button" onClick={() => setShowCal(value => !value)} aria-label={t('Choose booking date')}
                    className={`${controlClass} flex items-center justify-between gap-2 text-left font-semibold`}>
                    <span className="truncate">{fmtDate(date, locale)}</span><span aria-hidden="true" className="text-ink-soft">⌄</span>
                  </button>
                  {showCal && (
                    <div className="absolute top-full left-0 mt-1 bg-white border border-line rounded-lg shadow-lg z-50 p-3 w-64">
                      <div className="flex items-center justify-between mb-2">
                        <button onClick={() => { if (calMonth === 0) { setCalMonth(11); setCalYear(y => y - 1); } else setCalMonth(m => m - 1); }}
                          className="p-1 hover:bg-bronze-soft rounded text-xs text-ink-soft">&larr;</button>
                        <span className="text-xs font-semibold text-espresso">{new Date(calYear, calMonth).toLocaleDateString(locale === 'vi' ? 'vi-VN' : 'en-US', { month: 'long', year: 'numeric' })}</span>
                        <button onClick={() => { if (calMonth === 11) { setCalMonth(0); setCalYear(y => y + 1); } else setCalMonth(m => m + 1); }}
                          className="p-1 hover:bg-bronze-soft rounded text-xs text-ink-soft">&rarr;</button>
                      </div>
                      <div className="grid grid-cols-7 gap-0 text-center text-[10px] mb-1">
                        {(locale === 'vi' ? ['CN','T2','T3','T4','T5','T6','T7'] : ['Su','Mo','Tu','We','Th','Fr','Sa']).map(d => <span key={d} className="text-ink-soft py-1">{d}</span>)}
                      </div>
                      <div className="grid grid-cols-7 gap-0 text-center text-[10px]">
                        {calDays().map((day, i) => {
                          const sel = day === date.getDate() && calMonth === date.getMonth() && calYear === date.getFullYear();
                          const cellDate = day ? localDateStr(new Date(calYear, calMonth, day)) : '';
                          return (
                            <button key={i} onClick={() => { if (day && cellDate >= todayStr) { setDate(new Date(calYear, calMonth, day)); setShowCal(false); } }}
                              className={`py-1 rounded ${day ? (sel ? 'bg-espresso text-white' : cellDate === todayStr ? 'bg-bronze-soft text-espresso font-bold' : 'text-espresso hover:bg-bronze-soft') : ''}`}
                              disabled={!day || cellDate < todayStr}>{day || ''}</button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
                <button type="button" onClick={nextDay} aria-label={t('Next day')}
                  className="flex h-9 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-white text-espresso">&rarr;</button>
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
                  {courses.filter(course => course.courseType === 'addon').map(course => <div key={course.courseId} className="space-y-1 rounded px-2 py-1.5 hover:bg-cream">
                    <label className="flex cursor-pointer items-center gap-2 text-sm text-espresso">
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
              <input type="number" inputMode="numeric" min={1} step={1} aria-label={t('Guests')} aria-invalid={peopleInvalid} value={peopleText}
                onChange={event => {
                  const value = event.target.value;
                  setPeopleText(value);
                  setRemainingGuests(0);
                  const count = Number.parseInt(value, 10);
                  if (Number.isInteger(count) && count > 0) { setSelectedIds(ids => ids.slice(0, count)); setSelectedBedIds(ids => ids.slice(0, count)); }
                }} className={controlClass} />
            </label>
          </div>

          <div data-testid="booking-row-therapist" className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-2">
            <span className="w-[5.5rem] text-xs font-semibold text-ink-soft sm:w-20">{t('Therapist')}</span>
            <fieldset className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-espresso">
              <legend className="sr-only">{t('Therapist preference')}</legend>
              <label className="flex cursor-pointer items-center gap-1.5"><input type="radio" name="therapist-preference" checked={!therapistMode}
                onChange={() => { setPreference('any'); setProfile(null); setSelectedIds([]); }} />{t('Any qualified therapist')}</label>
              <label className="flex cursor-pointer items-center gap-1.5"><input type="radio" name="therapist-preference" checked={therapistMode}
                onChange={() => setPreference('specific')} />{t('Choose someone')}</label>
            </fieldset>
            {people === 1 && !therapistMode && <select aria-label={t('Gender preference')} value={preference} onChange={event => setPreference(event.target.value as typeof preference)}
              className="h-8 rounded-md border border-line bg-white px-2 text-xs text-espresso">
              <option value="any">{t('All genders')}</option><option value="Female">{t('Female therapist')}</option><option value="Male">{t('Male therapist')}</option>
            </select>}
            <span className="ml-auto text-xs font-semibold tabular-nums text-bronze-deep">{t('Total duration')}: {duration} {t('min')}</span>
          </div>
        </div>
        {(shopError || profileError || catalogError) && <p role="alert" className="mt-2 text-xs text-booked-deep">
          {t(shopError || profileError || catalogError)} <button type="button" onClick={() => {
            if (shopError) setShopReloadKey(value => value + 1);
            if (profileError) setProfileReloadKey(value => value + 1);
            if (catalogError) setCatalogReloadKey(value => value + 1);
          }} className="underline">{t('Try again')}</button>
        </p>}
        {!catalogError && shopId && catalogShopId === shopId && !selectedCourse && !catalogLoading && <p className="mt-2 text-xs text-ink-soft">{t('No bookable courses available')}</p>}
      </div>
      <div className="h-0.5 bg-espresso" />

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-ivory px-3 py-2 text-[11px] text-ink-soft sm:px-4">
        <ScheduleLegend />
        <span className="sm:ml-auto">{t(therapistMode ? 'Click a therapist’s green cell to book' : 'Click a green time to book')}</span>
      </div>

      <div className="min-w-0 bg-ivory">
        {peopleInvalid && <p role="alert" className="bg-nobed-soft px-4 py-2 text-sm text-espresso">{t('Enter a whole number of guests, 1 or more.')}</p>}
        {overBedLimit && <div role="alert" className="space-y-2 bg-nobed-soft px-4 py-3 text-sm text-espresso">
          <p className="font-semibold">{t('This branch has {beds} beds, so at most {beds} guests can be served at the same time.', { beds: bedLimit })}</p>
          <p>{t('Book {beds} guests now and the other {rest} guests for the next free time, or choose a branch with more beds.', { beds: bedLimit, rest: people - bedLimit })}</p>
          <button type="button" className="rounded-full bg-bronze px-4 py-2 text-xs font-semibold text-white hover:bg-bronze-deep"
            onClick={() => { setPeopleText(String(bedLimit)); setRemainingGuests(people - bedLimit); setSelectedIds(ids => ids.slice(0, bedLimit)); setSelectedBedIds(ids => ids.slice(0, bedLimit)); }}>
            {t('Book {beds} guests now', { beds: bedLimit })}
          </button>
        </div>}
        {!overBedLimit && remainingGuests > 0 && <p className="bg-bronze-soft px-4 py-2 text-sm text-espresso">{t('After this booking you can book the remaining {rest} guests for the next free time.', { rest: remainingGuests })}</p>}
        {incompatible && <div role="alert" className="bg-nobed-soft px-4 py-2 text-sm text-espresso">
          {t('This therapist is not qualified for the selected course or add-on.')} <button type="button" className="underline" onClick={() => { setProfile(null); setPreference('specific'); }}>{t('View other qualified therapists')}</button>
        </div>}
        {branchProfileConflict && <div role="alert" className="bg-nobed-soft px-4 py-2 text-sm text-espresso">
          {t('This therapist works at another branch.')} <button type="button" className="underline" onClick={() => { setProfile(null); setPreference('specific'); }}>{t('View other qualified therapists')}</button>
        </div>}
        {shopId && catalogShopId === shopId && selectedCourse && courseOption && duration > 0 && !incompatible && !branchProfileConflict && !overBedLimit && !peopleInvalid ? (
          <TherapistGantt
            shopId={shopId}
            date={dateStr}
            duration={duration}
            courseIds={chosen.map(item => item.courseId)}
            selectedTherapistIds={therapistMode ? selectedIds : undefined}
            onSelectedTherapistIdsChange={setSelectedIds}
            selectedBedIds={selectedBedIds}
            onSelectedBedIdsChange={setSelectedBedIds}
            maxSelectable={people}
            staffPicker={therapistMode}
            numberOfPeople={people}
            gender={people === 1 && (preference === 'Female' || preference === 'Male') ? preference : undefined}
            selectionMode={therapistMode && (people === 1 || selectedIds.length > 0) ? 'therapist' : 'capacity'}
            onSelectSlot={handleSlotClick}
          />
        ) : (
          !incompatible && !branchProfileConflict && !overBedLimit && <div className="py-5 text-center text-sm text-ink-soft">{t(shopLoading ? 'Loading branches...' : shopId && (catalogLoading || catalogShopId !== shopId) ? 'Loading courses...' : 'Select a shop with bookable services.')}</div>
        )}
      </div>
    </div>
  );
}
