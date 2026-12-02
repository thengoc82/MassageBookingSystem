'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useEffect, useRef, useCallback } from 'react';
import { api } from '@/lib/api';
import { localDateStr, timeToMin } from '@/lib/dates';
import { StaffAvatar, StaffProfileDialog, staffSubtitle } from '@/components/StaffProfile';
import type { Bed, Interval, ShiftWindow, TimeSlot, TherapistInfo } from '@/types';

interface BookingDetail {
  bookingId: number;
  bookingCode: string;
  startTime: string;
  endTime: string;
  courseName: string | null;
  status: string;
  bedName?: string | null;
}

interface Props {
  shopId: number;
  date: string;
  duration: number;
  courseIds?: number[];
  /** Therapists the customer picked (one per guest at most); rows and cell availability follow this choice. */
  selectedTherapistIds?: number[];
  onSelectedTherapistIdsChange?: (ids: number[]) => void;
  maxSelectable?: number;
  staffPicker?: boolean;
  numberOfPeople: number;
  startTime?: string;
  gender?: string;
  selectionMode?: 'capacity' | 'therapist';
  /** bedIds is set when the customer clicked (or ticked) beds on the board. */
  onSelectSlot?: (startTime: string, therapistId: number, bedIds?: number[]) => void;
  selectedBedIds?: number[];
  onSelectedBedIdsChange?: (ids: number[]) => void;
  showDetails?: boolean;
}

/** free: bookable, busy: a booking is in the way, nobed: staff free but every bed taken, off: outside shift, past: already gone */
type CellKind = 'free' | 'busy' | 'nobed' | 'nostaff' | 'off' | 'past';

const SLOT_MIN = 15;
const CELL_W = 72;
const REFRESH_MS = 30_000;

function shortCode(code: string) {
  return code.slice(-6);
}

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map(p => p[0]?.toUpperCase())
    .join('');
}

function buildBookingDetailsMap(
  bookings: any[],
  courseById: Record<number, string>
): Record<number, BookingDetail[]> {
  const map: Record<number, BookingDetail[]> = {};
  for (const b of bookings) {
    if (b.status !== 'Booked' && b.status !== 'CheckedIn') continue;

    const detail: BookingDetail = {
      bookingId: b.bookingId,
      bookingCode: b.bookingCode,
      startTime: b.startTime,
      endTime: b.endTime,
      courseName: courseById[b.bookingId] ?? null,
      status: b.status,
    };

    if (Array.isArray(b.therapistAssignments) && b.therapistAssignments.length > 0) {
      for (const ta of b.therapistAssignments) {
        if (!map[ta.therapistId]) map[ta.therapistId] = [];
        if (!map[ta.therapistId].some(x => x.bookingId === b.bookingId)) {
          map[ta.therapistId].push({ ...detail, bedName: ta.bedName ?? null });
        }
      }
    } else if (b.therapistId) {
      if (!map[b.therapistId]) map[b.therapistId] = [];
      if (!map[b.therapistId].some(x => x.bookingId === b.bookingId)) {
        map[b.therapistId].push(detail);
      }
    }
  }
  return map;
}

/** Public availability carries no customer data, only busy intervals; they render as anonymous "Booked" bars. */
function intervalsToDetails(intervals: Record<string, Interval[]> | undefined, seed: number): Record<number, BookingDetail[]> {
  const map: Record<number, BookingDetail[]> = {};
  for (const [id, list] of Object.entries(intervals ?? {})) {
    map[Number(id)] = (list ?? []).map((interval, index) => ({
      bookingId: -(seed + Number(id) * 1000 + index + 1),
      bookingCode: '',
      startTime: interval.startTime,
      endTime: interval.endTime,
      courseName: null,
      status: 'Booked',
    }));
  }
  return map;
}

export default function TherapistGantt({ shopId, date, duration, courseIds, selectedTherapistIds, onSelectedTherapistIdsChange, maxSelectable = 1, staffPicker, numberOfPeople, startTime, gender, selectionMode, onSelectSlot, selectedBedIds, onSelectedBedIdsChange, showDetails }: Props) {
  const { t } = useLocale();
  const [therapists, setTherapists] = useState<TherapistInfo[]>([]);
  const [slots, setSlots] = useState<TimeSlot[]>([]);
  const [shifts, setShifts] = useState<Record<string, ShiftWindow[]>>({});
  const [beds, setBeds] = useState<Bed[]>([]);
  const [bookingDetails, setBookingDetails] = useState<Record<number, BookingDetail[]>>({});
  const [bedDetails, setBedDetails] = useState<Record<number, BookingDetail[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [profile, setProfile] = useState<TherapistInfo | null>(null);
  const [view, setView] = useState<'staff' | 'beds'>('staff');
  const courseKey = courseIds?.join(',') || '';
  const [nowMin, setNowMin] = useState<number>(() => {
    const d = new Date();
    return d.getHours() * 60 + d.getMinutes();
  });
  const scrollRef = useRef<HTMLDivElement>(null);
  const scrolledFor = useRef<string>('');

  useEffect(() => {
    const id = setInterval(() => {
      const d = new Date();
      setNowMin(d.getHours() * 60 + d.getMinutes());
    }, 60_000);
    return () => clearInterval(id);
  }, []);

  const load = useCallback(async (silent: boolean, isCancelled: () => boolean) => {
    if (!silent) {
      setLoading(true);
      setError(null);
    }

    const slotParams: Record<string, string> = {
      date,
      duration: String(duration),
      numberOfPeople: String(numberOfPeople),
      show_therapists: 'true',
    };
    if (startTime) slotParams.startTime = startTime;
    if (gender) slotParams.gender = gender;
    if (courseKey) slotParams.courseIds = courseKey;

    const bookingParams: Record<string, string> = {
      shopId: String(shopId),
      dateFrom: date,
      dateTo: date,
      size: '200',
    };

    try {
      const [slotRes, bookingsRes]: any[] = await Promise.all([
        showDetails ? api.admin.getAvailableSlots(shopId, slotParams) : api.shops.getAvailableSlots(shopId, slotParams),
        showDetails ? api.admin.getBookings(bookingParams) : Promise.resolve(null),
      ]);
      if (isCancelled()) return;

      const slotsData = slotRes?.data ?? slotRes ?? [];
      setTherapists(slotRes?.therapists ?? []);
      setSlots(Array.isArray(slotsData) ? slotsData : []);
      setShifts(slotRes?.therapistShifts ?? {});
      setBeds(slotRes?.beds ?? []);

      if (showDetails) {
        const courseById: Record<number, string> = {};
        for (const arr of Object.values(slotRes?.therapistBookingDetails ?? {}) as any[][]) {
          for (const d of arr || []) {
            if (d?.courseName) courseById[d.bookingId] = d.courseName;
          }
        }
        const bookings = bookingsRes?.data?.data || bookingsRes?.data || [];
        setBookingDetails(buildBookingDetailsMap(Array.isArray(bookings) ? bookings : [], courseById));
      } else {
        setBookingDetails(intervalsToDetails(slotRes?.therapistBusy, 0));
      }
      setBedDetails(intervalsToDetails(slotRes?.bedBusy, 500_000));
      setError(null);
    } catch (err: any) {
      if (isCancelled() || silent) return;
      setError(err.message || 'Failed to load availability');
    } finally {
      if (!silent && !isCancelled()) setLoading(false);
    }
  }, [shopId, date, duration, courseKey, numberOfPeople, startTime, gender, showDetails]);

  useEffect(() => {
    let cancelled = false;
    const isCancelled = () => cancelled;
    load(false, isCancelled);
    // Keep the board live so a slot taken by someone else turns red without a reload.
    const id = setInterval(() => load(true, isCancelled), REFRESH_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [load, reloadKey]);

  const isToday = date === localDateStr();
  const firstMin = slots.length ? timeToMin(slots[0].startTime) : 0;
  const lastMin = slots.length ? timeToMin(slots[slots.length - 1].startTime) + SLOT_MIN : 0;
  const showNow = isToday && slots.length > 0 && nowMin >= firstMin && nowMin <= lastMin;
  const nowLeft = ((nowMin - firstMin) / SLOT_MIN) * CELL_W;

  // Bring the current time into view once per day/shop when the board first loads.
  useEffect(() => {
    if (loading || !showNow || !scrollRef.current) return;
    const key = `${shopId}-${date}`;
    if (scrolledFor.current === key) return;
    scrolledFor.current = key;
    scrollRef.current.scrollLeft = Math.max(0, nowLeft - 240);
  }, [loading, showNow, nowLeft, shopId, date]);

  const overlapping = useCallback((list: BookingDetail[] | undefined, startMin: number, endMin: number): BookingDetail | null => {
    for (const b of list || []) {
      if (startMin < timeToMin(b.endTime) && endMin > timeToMin(b.startTime)) return b;
    }
    return null;
  }, []);

  const buildSegments = useCallback((list: BookingDetail[] | undefined, kindOf: (slot: TimeSlot) => CellKind) => {
    type Seg = { type: 'cell'; slot: TimeSlot; kind: CellKind } | { type: 'booked'; booking: BookingDetail; count: number };
    const segs: Seg[] = [];
    let i = 0;
    while (i < slots.length) {
      const start = timeToMin(slots[i].startTime);
      const booking = overlapping(list, start, start + SLOT_MIN);
      if (booking) {
        let count = 0;
        while (i + count < slots.length) {
          const s = timeToMin(slots[i + count].startTime);
          const b = overlapping(list, s, s + SLOT_MIN);
          if (!b || b.bookingId !== booking.bookingId) break;
          count++;
        }
        segs.push({ type: 'booked', booking, count });
        i += count;
      } else {
        segs.push({ type: 'cell', slot: slots[i], kind: kindOf(slots[i]) });
        i++;
      }
    }
    return segs;
  }, [slots, overlapping]);

  if (loading) {
    return <div className="py-5 text-center text-sm text-ink-soft">{t("Loading therapist availability…")}</div>;
  }

  if (error) {
    return <div className="py-5 text-center"><p role="alert" className="text-booked-deep">{t("Could not load availability:")} {error}</p>
      <button type="button" onClick={() => setReloadKey(value => value + 1)} className="mt-3 rounded-full border border-line px-4 py-2 text-sm">{t("Try again")}</button></div>;
  }

  if (!slots.length) {
    return <div className="py-5 text-center text-sm text-ink-soft">{t("No time slots are available for this shop, date, and duration.")}</div>;
  }

  if (!therapists.length) {
    return <div className="py-5 text-center text-sm text-ink-soft">{t("No therapists match this selection.")}</div>;
  }

  const rowH = showDetails ? 64 : 48;
  const nameColW = showDetails ? 176 : 200;

  const selected = (selectedTherapistIds ?? []).filter(id => therapists.some(item => item.therapistId === id));
  const visibleTherapists = selected.length ? therapists.filter(item => selected.includes(item.therapistId)) : therapists;
  const isAvailable = (therapistId: number, slot: TimeSlot) =>
    slot.availableTherapistIds?.includes(therapistId) ?? false;
  // With a chosen group every chosen therapist must be free, and the branch must still have room for all guests.
  const choiceFree = (therapistId: number, slot: TimeSlot) =>
    isAvailable(therapistId, slot) && slot.availableCapacity >= numberOfPeople &&
    selected.every(id => isAvailable(id, slot));

  const toggleTherapist = (id: number) => {
    let next: number[];
    if (selected.includes(id)) next = selected.filter(value => value !== id);
    else if (maxSelectable <= 1) next = [id];
    else if (selected.length >= maxSelectable) return;
    else next = [...selected, id];
    onSelectedTherapistIdsChange?.(next);
  };

  const capacityMode = selectionMode ? selectionMode === 'capacity' : numberOfPeople > 1;
  // Customer boards show one row per bed whenever the branch has beds, except in the staff-first view.
  const bedMode = !showDetails && beds.length > 0 && (capacityMode || view === 'beds');
  const selectedBeds = (selectedBedIds ?? []).filter(id => beds.some(bed => bed.bedId === id));
  const visibleBeds = bedMode && selectedBeds.length ? beds.filter(bed => selectedBeds.includes(bed.bedId)) : beds;
  const toggleBed = (id: number) => {
    let next: number[];
    if (selectedBeds.includes(id)) next = selectedBeds.filter(value => value !== id);
    else if (numberOfPeople <= 1) next = [id];
    else if (selectedBeds.length >= numberOfPeople) return;
    else next = [...selectedBeds, id];
    onSelectedBedIdsChange?.(next);
  };
  const bedIdsFor = (bed: Bed) => (selectedBeds.length ? selectedBeds : [bed.bedId]);
  const timeHasPassed = (start: string) => date < localDateStr() ||
    (isToday && timeToMin(start) <= nowMin);
  const noTimes = !showDetails && !slots.some(slot => !timeHasPassed(slot.startTime) &&
    (capacityMode ? slot.availableCapacity >= numberOfPeople
      : visibleTherapists.some(item => choiceFree(item.therapistId, slot))));

  const onShift = (therapistId: number, startMin: number, endMin: number) =>
    (shifts[therapistId] || []).some(s => timeToMin(s.startTime) <= startMin && timeToMin(s.endTime) >= endMin);

  const staffKind = (item: TherapistInfo, slot: TimeSlot): CellKind => {
    if (timeHasPassed(slot.startTime)) return 'past';
    if (choiceFree(item.therapistId, slot)) return 'free';
    const start = timeToMin(slot.startTime);
    if (isAvailable(item.therapistId, slot)) return slot.availableBedCount === 0 ? 'nobed' : 'busy';
    if (overlapping(bookingDetails[item.therapistId], start, start + duration)) return 'busy';
    if (!onShift(item.therapistId, start, start + duration)) return 'off';
    return slot.availableBedCount === 0 ? 'nobed' : 'off';
  };

  // A bed cell is bookable when every chosen bed is free and the branch still has enough qualified staff and beds for the group.
  const bedKind = (bed: Bed, slot: TimeSlot): CellKind => {
    if (timeHasPassed(slot.startTime)) return 'past';
    const start = timeToMin(slot.startTime);
    const bedBusy = (id: number) => !!overlapping(bedDetails[id], start, start + duration);
    if (bedBusy(bed.bedId) || selectedBeds.some(bedBusy)) return 'busy';
    if (slot.availableCapacity >= numberOfPeople) return 'free';
    return slot.availableBedCount === 0 ? 'nobed' : 'nostaff';
  };

  const cellClass = (kind: CellKind) => {
    switch (kind) {
      case 'free': return 'cursor-pointer bg-free-soft hover:bg-[#BFE5CB]';
      case 'busy': return 'cursor-not-allowed bg-booked-soft';
      case 'nobed': return 'cursor-not-allowed bg-nobed-soft hatch-nobed';
      case 'nostaff': return 'cursor-not-allowed bg-booked-soft hatch-off';
      case 'off': return 'cursor-default bg-off hatch-off';
      default: return 'cursor-default bg-off';
    }
  };

  const kindTitle = (kind: CellKind) => kind === 'free' ? undefined : t(
    kind === 'busy' ? 'Not enough time for this session' : kind === 'nobed' ? 'No beds left' : kind === 'nostaff' ? 'No qualified therapist is free' : 'Off shift or past'
  );

  const nowLine = showNow ? (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute top-0 bottom-0 z-[5] w-0.5 bg-amber"
      style={{ left: nowLeft }}
    />
  ) : null;

  const renderBar = (booking: BookingDetail, count: number, key: string) => {
    const past = isToday && timeToMin(booking.endTime) <= nowMin;
    const live = booking.status === 'CheckedIn';
    const heading = booking.courseName || (booking.bookingCode ? `#${shortCode(booking.bookingCode)}` : t('Booked'));
    const detail = [`${booking.startTime} - ${booking.endTime}`, booking.bedName, booking.bookingCode && booking.courseName ? `#${shortCode(booking.bookingCode)}` : '']
      .filter(Boolean).join(' · ');
    return (
      <div key={key} className="h-full shrink-0 border-b border-line/60 p-1" style={{ width: count * CELL_W }}>
        <div
          title={`${heading} ${detail}`}
          className={`flex h-full flex-col justify-center overflow-hidden rounded-[10px] px-2.5 text-white ${live ? 'bg-booked-deep' : 'bg-booked'}`}
          style={{ opacity: past ? 0.6 : 1 }}
        >
          <span className="flex items-center gap-1.5 truncate text-[13px] font-semibold leading-tight">
            {live && <span aria-label={t("In session")} className="h-2 w-2 shrink-0 rounded-full bg-amber" />}
            {heading}
          </span>
          <span className="truncate text-xs leading-tight text-white/85">{detail}</span>
        </div>
      </div>
    );
  };

  const renderCell = (slot: TimeSlot, kind: CellKind, label: string, onClick: () => void, key: string) => (
    <div key={key} className="shrink-0" style={{ width: CELL_W }}>
      <button
        type="button"
        disabled={kind !== 'free'}
        onClick={() => kind === 'free' && onClick()}
        aria-label={label}
        title={kindTitle(kind)}
        className={`h-full w-full border-b border-r border-line/60 transition-colors ${cellClass(kind)}`}
      />
    </div>
  );

  return (
    <div className="relative min-w-0">
      {!capacityMode && beds.length > 0 && (
        <div className="flex items-center gap-2 border-b border-line bg-ivory px-3 py-1.5" role="tablist" aria-label={t('Schedule view')}>
          {(['staff', 'beds'] as const).map(mode => (
            <button
              key={mode}
              type="button"
              role="tab"
              aria-selected={view === mode}
              onClick={() => setView(mode)}
              className={`rounded-full px-4 py-1 text-xs font-medium transition-colors ${view === mode ? 'bg-espresso text-white' : 'text-ink-soft hover:bg-bronze-soft'}`}
            >
              {mode === 'staff' ? `${t('By therapist')} (${therapists.length})` : `${t('By bed')} (${beds.length})`}
            </button>
          ))}
        </div>
      )}

      {staffPicker && !showDetails && (
        <section aria-label={t('Choose your therapist')} className="border-b border-line bg-cream px-3 py-3 sm:px-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold text-espresso">{t('Choose your therapist')}</h3>
              <p className="text-xs text-ink-soft">{t(maxSelectable > 1
                ? 'Pick up to {count} therapists. The schedule shows only times when all of them are free; the other guests are assigned automatically.'
                : 'Pick a therapist to see only their free times, or click a green cell below.', { count: maxSelectable })}</p>
            </div>
            {selected.length > 0 && (
              <button type="button" onClick={() => onSelectedTherapistIdsChange?.([])} className="rounded-full border border-line px-3 py-1 text-xs text-espresso hover:bg-bronze-soft">
                {t('Clear selection')} ({selected.length}/{maxSelectable})
              </button>
            )}
          </div>
          <ul className="mt-3 flex gap-3 overflow-x-auto pb-1">
            {therapists.map(item => {
              const isSelected = selected.includes(item.therapistId);
              const full = !isSelected && maxSelectable > 1 && selected.length >= maxSelectable;
              return (
                <li key={item.therapistId} className="shrink-0">
                  <div className={`flex w-56 items-center gap-3 rounded-2xl border bg-ivory p-2.5 transition-colors ${isSelected ? 'border-bronze ring-2 ring-bronze/40' : 'border-line'} ${full ? 'opacity-50' : ''}`}>
                    <button
                      type="button"
                      aria-pressed={isSelected}
                      disabled={full}
                      onClick={() => toggleTherapist(item.therapistId)}
                      className="flex min-w-0 flex-1 items-center gap-3 text-left disabled:cursor-not-allowed"
                    >
                      <StaffAvatar staff={item} size={52} />
                      <span className="min-w-0">
                        <span className="block truncate text-sm font-semibold text-espresso">{item.name}</span>
                        {staffSubtitle(item, t) && <span className="block truncate text-[11px] text-ink-soft">{staffSubtitle(item, t)}</span>}
                        <span className={`mt-0.5 block text-[11px] font-medium ${isSelected ? 'text-free' : 'text-bronze-deep'}`}>{isSelected ? t('Selected') : t('Select')}</span>
                      </span>
                    </button>
                    <button type="button" aria-label={`Profile ${item.name}`} onClick={() => setProfile(item)} className="shrink-0 rounded-full border border-line px-2 py-1 text-xs text-ink-soft hover:bg-bronze-soft">i</button>
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {bedMode && !noTimes && (
        <p className="border-b border-line bg-cream px-3 py-2 text-xs text-ink-soft sm:px-4">
          {t(numberOfPeople > 1
            ? 'Tick up to {count} beds, or click a green cell to take that bed and let us assign the rest. Therapists are chosen on the next step.'
            : 'Click a green cell to take that bed at that time. You choose your therapist on the next step.', { count: numberOfPeople })}
        </p>
      )}

      {noTimes ? (
        <div className="py-5 text-center text-sm text-ink-soft">{t("No available times match this selection. Choose another date or preference.")}</div>
      ) : (
      <div className="flex min-h-0 w-full">
        {(!capacityMode || !showDetails) && (
          <div className="shrink-0 border-r border-line bg-ivory" style={{ width: nameColW }}>
            <div className="sticky top-0 z-20 flex h-10 items-center border-b border-line bg-ivory px-4 text-xs font-semibold text-ink-soft">
              {t(bedMode ? 'Bed' : capacityMode ? 'Time' : 'Therapist')}</div>
            {bedMode ? visibleBeds.map(bed => (
              <label key={bed.bedId} className="flex cursor-pointer items-center gap-2.5 border-b border-line/60 px-4 text-sm font-medium text-espresso" style={{ height: rowH }}>
                {numberOfPeople > 1 && (
                  <input
                    type="checkbox"
                    aria-label={t('Select {bed}', { bed: bed.name })}
                    checked={selectedBeds.includes(bed.bedId)}
                    disabled={!selectedBeds.includes(bed.bedId) && selectedBeds.length >= numberOfPeople}
                    onChange={() => toggleBed(bed.bedId)}
                    className="h-4 w-4 accent-bronze"
                  />
                )}
                <span aria-hidden="true" className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-bronze-soft text-xs font-semibold text-bronze-deep">{bed.name.replace(/\D/g, '') || initials(bed.name)}</span>
                <span className="truncate">{bed.name}</span>
              </label>
            )) : capacityMode ? <div className="flex items-center border-b border-line/60 px-4 text-xs font-semibold text-espresso" style={{ height: rowH }}>
              {t('Available staff')}
            </div> : visibleTherapists.map(item => (
              showDetails ? (
                <div key={item.therapistId} className="flex items-center gap-2.5 border-b border-line/60 px-4 text-sm font-medium text-espresso" style={{ height: rowH }}>
                  <StaffAvatar staff={item} size={32} />
                  <span className="truncate">{item.name}</span>
                </div>
              ) : (
                <button
                  key={item.therapistId}
                  type="button"
                  aria-label={`Profile ${item.name}`}
                  onClick={() => setProfile(item)}
                  className="flex w-full items-center gap-2.5 border-b border-line/60 px-4 text-left transition-colors hover:bg-bronze-soft"
                  style={{ height: rowH }}
                >
                  <StaffAvatar staff={item} size={36} />
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium text-espresso">{item.name}</span>
                    {staffSubtitle(item, t) && <span className="block truncate text-[11px] text-ink-soft">{staffSubtitle(item, t)}</span>}
                  </span>
                </button>
              )
            ))}
          </div>
        )}

        <div ref={scrollRef} className="min-w-0 flex-1 overflow-auto bg-ivory">
          <div className="relative" style={{ width: slots.length * CELL_W, minWidth: '100%' }}>
            <div className="sticky top-0 z-10 flex h-10 border-b border-line bg-ivory">
              {slots.map(slot => {
                const onHour = slot.startTime.endsWith(':00');
                return (
                  <div
                    key={slot.startTime}
                    className={`flex shrink-0 items-center border-r border-line/60 pl-2 text-xs last:border-r-0 ${
                      onHour ? 'font-semibold text-espresso' : 'text-ink-soft'
                    }`}
                    style={{ width: CELL_W }}
                  >
                    {slot.startTime}
                  </div>
                );
              })}
              {showNow && (
                <div
                  className="absolute top-1.5 z-[6] -translate-x-1/2 rounded-full bg-amber px-2 py-0.5 text-xs font-semibold text-espresso"
                  style={{ left: nowLeft }}
                >
                  {String(Math.floor(nowMin / 60)).padStart(2, '0')}:{String(nowMin % 60).padStart(2, '0')}
                </div>
              )}
            </div>

            {nowLine}

            {bedMode ? (
              visibleBeds.map(bed => (
                <div key={bed.bedId} className="flex" style={{ height: rowH }}>
                  {buildSegments(bedDetails[bed.bedId], slot => bedKind(bed, slot)).map(seg =>
                    seg.type === 'booked'
                      ? renderBar(seg.booking, seg.count, `bb-${bed.bedId}-${seg.booking.bookingId}`)
                      : renderCell(
                        seg.slot,
                        seg.kind,
                        seg.kind === 'free'
                          ? t('Book {bed} at {time}', { bed: bed.name, time: seg.slot.startTime })
                          : t('{bed} unavailable at {time}', { bed: bed.name, time: seg.slot.startTime }),
                        () => onSelectSlot?.(seg.slot.startTime, 0, bedIdsFor(bed)),
                        `bc-${bed.bedId}-${seg.slot.startTime}`,
                      )
                  )}
                </div>
              ))
            ) : capacityMode ? (
              <div className="flex" style={{ height: rowH }}>
                {slots.map(slot => {
                  const passed = timeHasPassed(slot.startTime);
                  const enough = slot.availableCapacity >= numberOfPeople && !passed;
                  const kind: CellKind = passed ? 'past' : enough ? 'free' : slot.availableBedCount === 0 ? 'nobed' : 'busy';
                  return (
                    <div key={slot.startTime} className="shrink-0" style={{ width: CELL_W }}>
                      <button
                        type="button"
                        disabled={!enough}
                        onClick={() => enough && onSelectSlot?.(slot.startTime, 0)}
                        aria-label={enough ? t('Book {time}', { time: slot.startTime }) : t('{time} unavailable', { time: slot.startTime })}
                        title={kindTitle(kind)}
                        className={`h-full w-full border-b border-r border-line/60 font-display text-base font-bold tabular-nums text-free transition-colors ${cellClass(kind)}`}
                      >{slot.availableCapacity}</button>
                    </div>
                  );
                })}
              </div>
            ) : (
              visibleTherapists.map(item => (
                <div key={item.therapistId} className="flex" style={{ height: rowH }}>
                  {buildSegments(bookingDetails[item.therapistId], slot => staffKind(item, slot)).map(seg =>
                    seg.type === 'booked'
                      ? renderBar(seg.booking, seg.count, `b-${item.therapistId}-${seg.booking.bookingId}`)
                      : renderCell(
                        seg.slot,
                        seg.kind,
                        seg.kind === 'free'
                          ? t('Book {therapist} at {time}', { therapist: item.name, time: seg.slot.startTime })
                          : t('{therapist} unavailable at {time}', { therapist: item.name, time: seg.slot.startTime }),
                        () => onSelectSlot?.(seg.slot.startTime, item.therapistId),
                        `a-${item.therapistId}-${seg.slot.startTime}`,
                      )
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
      )}
      <StaffProfileDialog
        staff={profile}
        onClose={() => setProfile(null)}
        profileHref={profile ? `/therapists/${profile.therapistId}` : undefined}
      />
    </div>
  );
}
