'use client';
import { useLocale } from "@/contexts/LocaleContext";

import Link from 'next/link';
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { api, clearCustomerBookingAccess, getCustomerBookingAccess, saveCustomerBookingAccess, savePaymentToken } from '@/lib/api';
import { bookableCourses, bookableOptions } from '@/lib/course-options';
import { localDateStr, timeToMin } from '@/lib/dates';
import { BUSY_CODES, busyMessageKey, normalizePhone, validateBookingDate, validateBookingTime, validatePhone } from '@/lib/validation';
import { StaffAvatar, staffSubtitle } from '@/components/StaffProfile';
import InvoicePaymentView from '@/components/payment/InvoicePaymentView';
import type { AppointmentHold, BedAvailability, BookingQuote, Course, CourseDuration, PaymentAttempt, Shop, SuggestedSlot, TherapistInfo, TimeSlot } from '@/types';

export interface BookingContext {
  shopId: number;
  bookingDate: string;
  startTime: string;
  duration: number;
  numberOfPeople: number;
  therapistId?: number;
  /** Staff chosen for a group (one distinct id per guest at most); the other guests are assigned automatically. */
  therapistIds?: number[];
  therapistGender?: 'Male' | 'Female';
  /** Beds picked on the schedule (one per guest at most); re-checked against the live bed map. */
  bedIds?: number[];
  /** Guests not covered by this booking, to be booked at a later time. */
  remaining?: number;
  selectedCourses?: { courseId: number; duration: number; price: number }[];
}

type Selection = Record<number, CourseDuration>;

function formatPrice(price: number, locale: 'vi' | 'en') {
  return `${price.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US')} VND`;
}

function validContext(value: BookingContext | null): value is BookingContext {
  const date = value?.bookingDate || '';
  const parsedDate = /^\d{4}-\d{2}-\d{2}$/.test(date) ? new Date(`${date}T00:00:00`) : null;
  return !!value && Number.isInteger(value.shopId) && value.shopId > 0 &&
    !!parsedDate && !Number.isNaN(parsedDate.getTime()) &&
    `${parsedDate.getFullYear()}-${String(parsedDate.getMonth() + 1).padStart(2, '0')}-${String(parsedDate.getDate()).padStart(2, '0')}` === date &&
    /^([01]\d|2[0-3]):[0-5]\d$/.test(value.startTime) &&
    Number.isInteger(value.duration) && value.duration > 0 &&
    Number.isInteger(value.numberOfPeople) && value.numberOfPeople > 0 &&
    (value.therapistId === undefined || (Number.isInteger(value.therapistId) && value.therapistId > 0)) &&
    (value.therapistGender === undefined || ['Male', 'Female'].includes(value.therapistGender)) &&
    !(value.therapistId && value.therapistGender) &&
    (value.therapistIds === undefined || (value.numberOfPeople > 1 && value.therapistIds.length > 0 &&
      value.therapistIds.length <= value.numberOfPeople && new Set(value.therapistIds).size === value.therapistIds.length &&
      value.therapistIds.every(id => Number.isInteger(id) && id > 0) && !value.therapistId && !value.therapistGender)) &&
    (value.bedIds === undefined || (value.bedIds.length <= value.numberOfPeople && new Set(value.bedIds).size === value.bedIds.length &&
      value.bedIds.every(id => Number.isInteger(id) && id > 0))) &&
    (value.remaining === undefined || (Number.isInteger(value.remaining) && value.remaining > 0)) &&
    (value.numberOfPeople === 1 || (!value.therapistId && !value.therapistGender));
}

interface Assignment { personIndex: number; therapistName: string; bedName?: string | null }

interface CreatedBooking {
  bookingId?: number;
  bookingCode?: string;
  status?: string;
  paymentMethod?: 'QR' | 'PAY_AT_COUNTER' | null;
  paymentStatus?: string | null;
  totalAmount?: number;
  currency?: string;
  therapistName?: string;
  therapistAssignments?: Assignment[];
  hold?: AppointmentHold;
  payment?: PaymentAttempt;
  paymentToken?: string;
  invoiceUrl?: string;
}

function responseData<T>(response: T[] | { data?: T[] }): T[] {
  return Array.isArray(response) ? response : response.data || [];
}

export interface RetargetRequest {
  date: string;
  startTime: string;
  therapistIds: number[];
}

interface BookingFormProps {
  context: BookingContext | null;
  onConfirmed?: (startTime: string) => void;
  /** Called when the customer picks another time; the host page should update the booking context. */
  onRetarget?: (target: RetargetRequest) => void;
}

interface Draft {
  phone: string;
  notes: string;
  selected: Selection;
  /** Choices made in this form; they survive re-targeting to another time (busy ones are dropped with a notice). */
  staff?: number[];
  beds?: number[];
  mode?: 'any' | 'choose';
  gender?: 'Male' | 'Female';
}

interface Alternative {
  date: string;
  startTime: string;
  endTime: string;
  therapists?: { therapistId: number; name: string }[];
  suggested?: boolean;
}

export default function BookingForm(props: BookingFormProps) {
  const context = props.context;
  // What the customer typed survives re-targeting the form to another time (the content below is re-keyed).
  const [draft, setDraft] = useState<Draft>({ phone: '', notes: '', selected: {} });
  const key = context ? [context.shopId, context.bookingDate, context.startTime,
    context.duration, context.numberOfPeople, context.therapistId, context.therapistIds?.join(','), context.bedIds?.join(','), context.therapistGender, context.remaining, JSON.stringify(context.selectedCourses)].join(':') : 'missing';
  return <BookingFormContent key={key} initialDraft={draft} onDraftChange={setDraft} {...props} />;
}

function StaffSummary({ staff }: { staff: TherapistInfo }) {
  const { t } = useLocale();
  return <div className="flex items-center gap-3 rounded-xl border border-line bg-cream p-3" data-testid="staff-summary">
    <StaffAvatar staff={staff} size={48} />
    <div className="min-w-0 text-sm">
      <p className="font-semibold text-espresso">{staff.name}</p>
      <p className="text-ink-soft">
        {staff.experienceYears != null && <span>{t('{years} years of experience', { years: staff.experienceYears })}</span>}
        {staff.experienceYears != null && staff.specialties && ' · '}
        {staff.specialties && <span>{staff.specialties}</span>}
      </p>
    </div>
  </div>;
}

function BookingFormContent({ context, onConfirmed, onRetarget, initialDraft, onDraftChange }: BookingFormProps & { initialDraft: Draft; onDraftChange: (draft: Draft) => void }) {
  const { locale, t } = useLocale();
  const [shop, setShop] = useState<Shop | null>(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [selected, setSelected] = useState<Selection>(() => context?.selectedCourses === undefined ? initialDraft.selected : Object.fromEntries(
    context.selectedCourses.filter(item => Number.isInteger(item.courseId) && Number.isInteger(item.duration) && Number.isInteger(item.price))
      .map(item => [item.courseId, { duration: item.duration, price: item.price }])));
  const [phone, setPhone] = useState(initialDraft.phone);
  const [phoneTouched, setPhoneTouched] = useState(!!initialDraft.phone);
  const [notes, setNotes] = useState(initialDraft.notes);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [errorKind, setErrorKind] = useState<'busy' | 'error'>('error');
  const [bookingTime, setBookingTime] = useState(context?.startTime || '');
  const [alternatives, setAlternatives] = useState<Alternative[]>([]);
  const [recoveryState, setRecoveryState] = useState<'none' | 'loading' | 'ready' | 'empty' | 'error'>('none');
  const [confirmation, setConfirmation] = useState<{
    id?: number; code: string; therapist?: string; beds?: string; guests: Assignment[];
    paymentMethod?: 'QR' | 'PAY_AT_COUNTER' | null; paymentStatus?: string | null;
  } | null>(null);
  const [paymentMethod, setPaymentMethod] = useState<'QR' | 'PAY_AT_COUNTER'>('QR');
  const [pendingPaymentBookingId, setPendingPaymentBookingId] = useState<number | null>(null);
  const [verifiedPhone, setVerifiedPhone] = useState<string | null>(() => getCustomerBookingAccess()?.phone || null);
  const [otpCode, setOtpCode] = useState('');
  const [otpSent, setOtpSent] = useState(false);
  const [otpLoading, setOtpLoading] = useState(false);
  const [otpError, setOtpError] = useState('');
  const [otpNotice, setOtpNotice] = useState('');
  const [quote, setQuote] = useState<BookingQuote | null>(null);
  const [quoteLoading, setQuoteLoading] = useState(false);
  const contextStaffIds = context?.numberOfPeople === 1
    ? (context.therapistId ? [context.therapistId] : [])
    : (context?.therapistIds || []);
  const [allStaff, setAllStaff] = useState<TherapistInfo[]>([]);
  const [staffOptions, setStaffOptions] = useState<TherapistInfo[]>([]);
  const [freeStaff, setFreeStaff] = useState<number[] | null>(null);
  const [staffError, setStaffError] = useState(false);
  const [staffNotice, setStaffNotice] = useState(false);
  const [staffRefresh, setStaffRefresh] = useState(0);
  const [pickedStaff, setPickedStaff] = useState<number[]>(() => initialDraft.staff ?? contextStaffIds);
  const [staffMode, setStaffMode] = useState<'any' | 'choose'>(() => (initialDraft.staff ?? contextStaffIds).length > 0 ? 'choose' : (initialDraft.mode ?? 'any'));
  const [genderPref, setGenderPref] = useState<'Male' | 'Female' | undefined>(initialDraft.gender ?? context?.therapistGender);
  const [beds, setBeds] = useState<BedAvailability[] | null>(null);
  const [pickedBeds, setPickedBeds] = useState<number[]>(() => initialDraft.beds ?? context?.bedIds ?? []);
  const [bedNotice, setBedNotice] = useState(false);
  const [bedRefresh, setBedRefresh] = useState(0);
  const [nearbyMode, setNearbyMode] = useState(false);
  const submittingRef = useRef(false);
  const recoveryRequest = useRef(0);
  const busyRef = useRef<HTMLDivElement>(null);
  const pickedStaffRef = useRef(pickedStaff);
  const pickedBedsRef = useRef(pickedBeds);
  useEffect(() => { pickedStaffRef.current = pickedStaff; pickedBedsRef.current = pickedBeds; });

  useEffect(() => {
    onDraftChange({ phone, notes, selected, staff: pickedStaff, beds: pickedBeds, mode: staffMode, gender: genderPref });
  }, [onDraftChange, phone, notes, selected, pickedStaff, pickedBeds, staffMode, genderPref]);

  const shopId = context?.shopId;
  useEffect(() => {
    if (!shopId || !Number.isInteger(shopId)) return;
    let active = true;
    Promise.all([api.shops.getById(shopId), api.shops.getCourses(shopId)])
      .then(([shopResult, courseResult]) => {
        if (!active) return;
        setShop((shopResult.data || shopResult) as Shop);
        setCourses(bookableCourses(responseData<Course>(courseResult)));
        setLoadError('');
      })
      .catch(() => { if (active) setLoadError('Could not load this shop’s courses. Refresh the page to try again.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [shopId]);

  useEffect(() => {
    if (!shopId || staffMode !== 'choose') return;
    let active = true;
    Promise.resolve().then(() => api.shops.getTherapists(shopId))
      .then(result => { if (active) setAllStaff(responseData<TherapistInfo>(result)); })
      .catch(() => { /* Profiles are optional; the booking works without them. */ });
    return () => { active = false; };
  }, [shopId, staffMode]);

  const contextOk = validContext(context);
  const bookingDate = context?.bookingDate;
  const reservedMinutes = context?.duration;
  useEffect(() => {
    if (!shopId || !bookingDate || !reservedMinutes || !contextOk || shop?.bedCount === 0) return;
    let active = true;
    Promise.resolve().then(() => api.shops.getBedAvailability(shopId, { date: bookingDate, startTime: bookingTime, duration: String(reservedMinutes) }))
      .then(result => {
        if (!active) return;
        const list = responseData<BedAvailability>(result);
        setBeds(list);
        // Drop picked beds that were taken in the meantime and say so.
        const free = (id: number) => list.some(bed => bed.bedId === id && bed.isAvailable);
        if (pickedBedsRef.current.some(id => !free(id))) {
          setPickedBeds(current => current.filter(free));
          setBedNotice(true);
        }
      })
      .catch(() => { if (active) setBeds(null); });
    return () => { active = false; };
  }, [shopId, bookingDate, bookingTime, reservedMinutes, contextOk, shop?.bedCount, bedRefresh]);

  const chosen = useMemo(() => courses.flatMap(course => {
    const choice = selected[course.courseId];
    const option = bookableOptions(course).find(item =>
      item.duration === choice?.duration && item.price === choice?.price);
    return option ? [{ course, duration: option.duration, price: option.price }] : [];
  }), [courses, selected]);
  const chosenMain = chosen.filter(item => item.course.courseType === 'main');
  const chosenAddons = chosen.filter(item => item.course.courseType === 'addon');
  const totalDuration = chosen.reduce((total, item) => total + item.duration, 0);
  const remaining = (context?.duration || 0) - totalDuration;
  const pricePerGuest = chosen.reduce((total, item) => total + item.price, 0);
  const totalPrice = pricePerGuest * (context?.numberOfPeople || 0);
  const staffCourseKey = chosenMain.length ? chosen.map(item => item.course.courseId).join(',') : '';
  const guests = context?.numberOfPeople;
  useEffect(() => {
    if (staffMode !== 'choose' || !shopId || !contextOk || !bookingDate || !reservedMinutes || !guests || !staffCourseKey) return;
    let active = true;
    Promise.resolve().then(() => {
      setFreeStaff(null);
      setStaffError(false);
      return api.shops.getAvailableSlots(shopId, {
        date: bookingDate, duration: String(reservedMinutes), numberOfPeople: String(guests),
        startTime: bookingTime, show_therapists: 'true', courseIds: staffCourseKey,
      });
    }).then(result => {
      if (!active) return;
      const body = result as { data?: TimeSlot[]; therapists?: TherapistInfo[] };
      const free = (body.data || []).find(slot => slot.startTime === bookingTime)?.availableTherapistIds || [];
      setStaffOptions(body.therapists || []);
      setFreeStaff(free);
      if (pickedStaffRef.current.some(id => !free.includes(id))) {
        setPickedStaff(current => current.filter(id => free.includes(id)));
        setStaffNotice(true);
      }
    }).catch(() => { if (active) { setStaffError(true); setFreeStaff([]); } });
    return () => { active = false; };
  }, [staffMode, shopId, contextOk, bookingDate, bookingTime, reservedMinutes, guests, staffCourseKey, staffRefresh]);

  const staffCards = staffOptions.length ? staffOptions : allStaff;
  const staffProfile = (id: number) => staffOptions.find(item => item.therapistId === id) || allStaff.find(item => item.therapistId === id);
  const staffList = pickedStaff.flatMap(id => { const profile = staffProfile(id); return profile ? [profile] : []; });
  const normalizedPhone = normalizePhone(phone.trim());
  const phoneError = validatePhone(phone);
  const phoneValid = !phoneError;
  const showPhoneError = !!phoneError && (phoneTouched || phone !== '');
  const isPhoneVerified = phoneValid && verifiedPhone === normalizedPhone && getCustomerBookingAccess()?.phone === normalizedPhone;
  const slotError = context
    ? validateBookingDate(context.bookingDate) || validateBookingTime(context.bookingDate, bookingTime, context.duration, shop?.openTime, shop?.closeTime)
    : null;
  const specificTherapistId = context?.numberOfPeople === 1 ? pickedStaff[0] : undefined;
  const bedCount = shop?.bedCount ?? 0;
  const overCapacity = !!context && bedCount > 0 && context.numberOfPeople > bedCount;
  const freeBeds = beds ? beds.filter(bed => bed.isAvailable).length : 0;
  const therapistGender = context?.numberOfPeople === 1 && !specificTherapistId && staffMode === 'any' ? genderPref : undefined;
  const ready = validContext(context) && !!shop?.shopName && shop.status === 'Open' && !loading && !loadError &&
    chosenMain.length > 0 && remaining === 0 && phoneValid && isPhoneVerified && !slotError && !overCapacity && /^([01]\d|2[0-3]):[0-5]\d$/.test(bookingTime);

  useEffect(() => {
    const access = getCustomerBookingAccess();
    if (phoneValid && access?.phone === normalizedPhone) {
      setVerifiedPhone(normalizedPhone);
      setOtpSent(false);
      setOtpError('');
    } else {
      setVerifiedPhone(null);
      setQuote(null);
    }
  }, [normalizedPhone, phoneValid]);

  const quoteCoursesKey = useMemo(
    () => chosen.map(item => `${item.course.courseId}:${item.duration}:${item.price}`).join(','),
    [chosen]
  );

  useEffect(() => {
    if (!isPhoneVerified || !context || chosenMain.length === 0 || remaining !== 0) {
      setQuote(null);
      return;
    }
    let active = true;
    setQuoteLoading(true);
    const services = Array.from({ length: context.numberOfPeople }, (_, index) =>
      chosenMain.map(item => ({ personIndex: index + 1, courseId: item.course.courseId }))).flat();
    const addOns = Array.from({ length: context.numberOfPeople }, (_, index) =>
      chosenAddons.map(item => ({ personIndex: index + 1, courseId: item.course.courseId }))).flat();
    api.bookings.quote({
      phoneNumber: normalizedPhone,
      shopId: context.shopId,
      duration: context.duration,
      numberOfPeople: context.numberOfPeople,
      courseId: chosenMain[0].course.courseId,
      services,
      addOns,
      selectedCourses: chosen.map(item => ({ courseId: item.course.courseId, duration: item.duration, price: item.price })),
    })
      .then((res: { data?: BookingQuote } | BookingQuote) => {
        if (!active) return;
        const data = (res as { data?: BookingQuote }).data || (res as BookingQuote);
        setQuote(data);
      })
      .catch((cause: unknown) => {
        if (!active) return;
        const status = (cause as { status?: number } | null)?.status;
        if (status === 401 || status === 403) {
          clearCustomerBookingAccess();
          setVerifiedPhone(null);
          setQuote(null);
        }
      })
      .finally(() => {
        if (active) setQuoteLoading(false);
      });
    return () => { active = false; };
  }, [isPhoneVerified, normalizedPhone, context, chosenMain.length, remaining, quoteCoursesKey]);

  async function handleSendOtp() {
    setPhoneTouched(true);
    if (!phoneValid || otpLoading) return;
    setOtpLoading(true);
    setOtpError('');
    setOtpNotice('');
    try {
      const response = await api.bookings.requestAccessCode(normalizedPhone);
      setOtpSent(true);
      setOtpCode('');
      setOtpNotice(response.data?.delivery === 'terminal'
        ? t('Verification code sent. Check the API terminal for the 6-digit code.')
        : t('Verification code sent to your phone number.'));
    } catch (cause: unknown) {
      setOtpError(cause instanceof Error ? cause.message : t('Could not send verification code.'));
    } finally {
      setOtpLoading(false);
    }
  }

  async function handleVerifyOtp() {
    if (!phoneValid || !/^\d{6}$/.test(otpCode.trim()) || otpLoading) return;
    setOtpLoading(true);
    setOtpError('');
    try {
      const response = await api.bookings.verifyAccessCode(normalizedPhone, otpCode.trim());
      saveCustomerBookingAccess(normalizedPhone, response.data.accessToken);
      setVerifiedPhone(normalizedPhone);
      setOtpSent(false);
      setOtpCode('');
      setOtpNotice('');
    } catch (cause: unknown) {
      setOtpError(cause instanceof Error ? cause.message : t('Invalid or expired verification code.'));
    } finally {
      setOtpLoading(false);
    }
  }

  function slotQuery(booking: BookingContext) {
    return {
      date: booking.bookingDate,
      duration: booking.duration,
      numberOfPeople: booking.numberOfPeople,
      ...(chosen.length ? { courseIds: chosen.map(item => item.course.courseId).join(',') } : {}),
      ...(pickedStaff.length ? { show_therapists: true } : {}),
      ...(therapistGender ? { gender: therapistGender } : {}),
    };
  }

  function matchesChoice(slot: TimeSlot, booking: BookingContext) {
    return slot.availableCapacity >= booking.numberOfPeople &&
      pickedStaff.every(id => !!slot.availableTherapistIds?.includes(id));
  }

  function isFutureTime(time: string, date: string) {
    const today = localDateStr();
    return date > today || (date === today && timeToMin(time) >
      new Date().getHours() * 60 + new Date().getMinutes());
  }

  async function refreshAlternatives(knownSlots?: TimeSlot[]) {
    if (!context) return;
    const requestId = ++recoveryRequest.current;
    setNearbyMode(false);
    setRecoveryState('loading');
    try {
      const slots = knownSlots || responseData<TimeSlot>(await api.shops.getAvailableSlots(context.shopId, slotQuery(context)));
      if (requestId !== recoveryRequest.current) return;
      const choices = slots.filter(slot => slot.startTime !== bookingTime && matchesChoice(slot, context) &&
        isFutureTime(slot.startTime, context.bookingDate));
      choices.sort((a, b) => Math.abs(timeToMin(a.startTime) - timeToMin(bookingTime)) -
        Math.abs(timeToMin(b.startTime) - timeToMin(bookingTime)) || a.startTime.localeCompare(b.startTime));
      setAlternatives(choices.slice(0, 8).map(slot => ({ date: context.bookingDate, startTime: slot.startTime, endTime: slot.endTime })));
      setRecoveryState(choices.length ? 'ready' : 'empty');
    } catch {
      if (requestId !== recoveryRequest.current) return;
      setAlternatives([]);
      setRecoveryState('error');
    }
  }

  function showBusy(messageKey: string) {
    setErrorKind('busy');
    setError(messageKey);
    requestAnimationFrame(() => busyRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'center' }));
  }

  function applySuggestions(suggestions: SuggestedSlot[]) {
    recoveryRequest.current++;
    setNearbyMode(true);
    setAlternatives(suggestions.map(item => ({
      date: item.date, startTime: item.startTime, endTime: item.endTime,
      therapists: item.availableTherapists, suggested: true,
    })));
    setRecoveryState(suggestions.length ? 'ready' : 'empty');
  }

  function pickAlternative(option: Alternative) {
    if (onRetarget && (option.suggested || option.date !== context?.bookingDate)) {
      onRetarget({ date: option.date, startTime: option.startTime, therapistIds: (option.therapists || []).map(item => item.therapistId) });
      return;
    }
    if (option.date !== context?.bookingDate) return;
    setBookingTime(option.startTime);
    setRecoveryState('none');
    setError('');
  }

  function dayLabel(date: string) {
    const today = localDateStr();
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    if (date === today) return t('Today');
    if (date === localDateStr(tomorrow)) return t('Tomorrow');
    return new Date(`${date}T00:00:00`).toLocaleDateString(locale === 'vi' ? 'vi-VN' : 'en-US', { weekday: 'short', day: 'numeric', month: 'numeric' });
  }

  function toggleBed(bedId: number) {
    if (!context) return;
    setPickedBeds(current => current.includes(bedId) ? current.filter(id => id !== bedId)
      : context.numberOfPeople === 1 ? [bedId]
      : current.length >= context.numberOfPeople ? current : [...current, bedId]);
  }

  function toggleStaff(id: number) {
    if (!context) return;
    setStaffNotice(false);
    setPickedStaff(current => current.includes(id) ? current.filter(item => item !== id)
      : context.numberOfPeople === 1 ? [id]
      : current.length >= context.numberOfPeople ? current : [...current, id]);
  }

  function choose(courseId: number, option: CourseDuration) {
    setSelected(current => {
      const next = { ...current };
      if (next[courseId]?.duration === option.duration && next[courseId]?.price === option.price) delete next[courseId];
      else next[courseId] = option;
      return next;
    });
    setError('');
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ready || !context || submittingRef.current) return;
    submittingRef.current = true;
    setSubmitting(true);
    setError('');
    setErrorKind('error');
    let stage: 'precheck' | 'create' = 'precheck';
    try {
      const slotResult = await api.shops.getAvailableSlots(context.shopId, slotQuery(context));
      const slots = responseData<TimeSlot>(slotResult);
      const available = isFutureTime(bookingTime, context.bookingDate) &&
        slots.some(slot => slot.startTime === bookingTime && matchesChoice(slot, context));
      if (!available) {
        showBusy('This appointment time is no longer available. Choose another time below.');
        await refreshAlternatives(slots);
        return;
      }

      const services = Array.from({ length: context.numberOfPeople }, (_, index) =>
        chosenMain.map(item => ({ personIndex: index + 1, courseId: item.course.courseId }))).flat();
      const addOns = Array.from({ length: context.numberOfPeople }, (_, index) =>
        chosenAddons.map(item => ({ personIndex: index + 1, courseId: item.course.courseId }))).flat();
      stage = 'create';
      const result = await api.bookings.create({
        phoneNumber: normalizedPhone,
        shopId: context.shopId,
        bookingDate: context.bookingDate,
        startTime: bookingTime,
        duration: context.duration,
        numberOfPeople: context.numberOfPeople,
        courseId: chosenMain[0].course.courseId,
        services,
        addOns,
        selectedCourses: chosen.map(item => ({ courseId: item.course.courseId, duration: item.duration, price: item.price })),
        paymentMethod,
        notes: notes.trim() || undefined,
        ...(pickedStaff.length ? {
          therapistPreferenceType: 'specific',
          therapistPreferenceValue: context.numberOfPeople === 1 ? String(pickedStaff[0]) : pickedStaff,
        } : therapistGender ? {
          therapistPreferenceType: 'gender',
          therapistPreferenceValue: therapistGender,
        } : {}),
        ...(pickedBeds.length ? { bedIds: pickedBeds } : {}),
      }) as CreatedBooking & { data?: CreatedBooking };
      const data = result.data || result;
      if (data.status === 'PENDING_PAYMENT' && data.bookingId && data.paymentToken) {
        savePaymentToken(data.bookingId, data.paymentToken);
        setPendingPaymentBookingId(data.bookingId);
        onConfirmed?.(bookingTime);
        return;
      }
      const bedNames = [...new Set((data.therapistAssignments || []).map(item => item.bedName).filter((name): name is string => !!name))].join(', ');
      setConfirmation({
        id: data.bookingId, code: data.bookingCode || '', therapist: data.therapistName, beds: bedNames || undefined,
        guests: [...(data.therapistAssignments || [])].sort((a, b) => a.personIndex - b.personIndex),
        paymentMethod: data.paymentMethod ?? paymentMethod,
        paymentStatus: data.paymentStatus ?? 'unpaid',
      });
      onConfirmed?.(bookingTime);
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : 'Booking failed. Please try again.';
      const code = (cause as { code?: string } | null)?.code;
      if (stage === 'precheck') {
        setError(`Could not check available times: ${message}. Try again.`);
        setRecoveryState('error');
      } else if (code && BUSY_CODES.includes(code)) {
        if (code === 'NO_BED_AVAILABLE') setBedRefresh(value => value + 1);
        setStaffRefresh(value => value + 1);
        showBusy(busyMessageKey(code) || 'This appointment time is no longer available. Choose another time below.');
        const suggested = (cause as { details?: { suggestedSlots?: SuggestedSlot[] } } | null)?.details?.suggestedSlots;
        if (Array.isArray(suggested)) applySuggestions(suggested);
        else await refreshAlternatives();
      } else if (code === 'UNAUTHORIZED' || code === 'FORBIDDEN' || (cause as { status?: number } | null)?.status === 401 || (cause as { status?: number } | null)?.status === 403) {
        clearCustomerBookingAccess();
        setVerifiedPhone(null);
        setQuote(null);
        setError(t('Please verify your phone number before confirming your booking.'));
      } else if (code === 'SHOP_CLOSED') {
        showBusy('This appointment time is no longer available. Choose another time below.');
        await refreshAlternatives();
      } else if (code === 'BOOKING_CONFLICT') {
        setError('Booking confirmation was busy. Refresh available times or try again.');
        await refreshAlternatives();
      } else {
        setError(message);
      }
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  }

  if (pendingPaymentBookingId !== null) {
    return (
      <main className="min-h-screen bg-cream px-4 py-8 sm:py-12">
        <InvoicePaymentView bookingId={pendingPaymentBookingId} />
      </main>
    );
  }

  if (confirmation) return <main className="min-h-screen bg-cream px-4 py-12">
    <div className="mx-auto max-w-lg space-y-4">
      <div className="relative rounded-2xl border border-line bg-ivory p-8 text-center shadow-sm" data-testid="booking-confirmation">
        <Link href="/" aria-label={t("Close")} data-testid="confirmation-close"
          className="absolute right-3 top-3 flex h-10 w-10 items-center justify-center rounded-full text-2xl leading-none text-ink-soft hover:bg-bronze-soft hover:text-espresso">×</Link>
        <div className="mb-3 text-4xl text-bronze" aria-hidden="true">✓</div>
        <h1 className="text-2xl font-bold text-espresso">{t("Booking confirmed")}</h1>
        <p className="mt-3 text-ink-soft">{t("Your booking code is")}</p>
        <p className="mt-2 text-2xl font-bold tracking-wide text-espresso">{confirmation.code}</p>
        {confirmation.guests.length > 1
          ? <ul className="mt-4 space-y-1 text-left text-sm text-ink-soft" data-testid="guest-assignments">
            {confirmation.guests.map(guest => <li key={guest.personIndex}>
              <strong className="text-espresso">{t('Guest {number}', { number: guest.personIndex })}</strong>: {guest.therapistName}{guest.bedName ? ` · ${guest.bedName}` : ''}
            </li>)}
          </ul>
          : <>
            {confirmation.therapist && <p className="mt-3 text-sm text-ink-soft">{t("Therapist:")} {confirmation.therapist}</p>}
            {confirmation.beds && <p className="mt-1 text-sm text-ink-soft">{t("Bed:")} {confirmation.beds}</p>}
          </>}
        {confirmation.paymentMethod && (
          <p className="mt-3 text-sm text-ink-soft">
            {t('Payment method')}: <strong className="text-espresso">{t(confirmation.paymentMethod === 'PAY_AT_COUNTER' ? 'Pay at counter' : 'Scan QR code')}</strong>
            {' · '}
            <span className="font-medium text-espresso">{t(confirmation.paymentStatus === 'paid' ? 'Paid' : 'Unpaid')}</span>
          </p>
        )}
        <div className="mt-6 flex flex-col justify-center gap-3 sm:flex-row">
          {confirmation.id && <Link href={`/bookings/${confirmation.id}?customer=1`} data-testid="view-bill"
            className="inline-flex w-full items-center justify-center rounded-full bg-bronze px-5 py-3 font-semibold text-white hover:bg-bronze-deep sm:w-auto sm:min-w-40">{t("View booking")}</Link>}
          <Link href="/" className="inline-flex w-full items-center justify-center rounded-full border border-bronze px-5 py-3 font-semibold text-bronze-deep hover:bg-bronze-soft sm:w-auto sm:min-w-40">{t("Close")}</Link>
        </div>
      </div>
      {context?.remaining && context.remaining > 0 && <div className="rounded-2xl border border-nobed bg-nobed-soft p-6" data-testid="remaining-guests">
        <h2 className="text-lg font-bold text-espresso">{t('Book the remaining {count} guests', { count: context.remaining })}</h2>
        <p className="mt-2 text-sm text-ink-soft">{t('This booking uses every bed at the branch. Choose the next free time for the other guests; mention booking code {code} if you need help.', { code: confirmation.code })}</p>
        <a className="mt-4 inline-flex rounded-full bg-bronze px-5 py-2.5 text-sm font-semibold text-white hover:bg-bronze-deep"
          href={`/dashboard?shopId=${context.shopId}&people=${context.remaining}&date=${context.bookingDate}`}>{t('Choose a time for {count} guests', { count: context.remaining })}</a>
      </div>}
    </div>
  </main>;

  const dateLabel = context?.bookingDate && /^\d{4}-\d{2}-\d{2}$/.test(context.bookingDate)
    ? new Date(`${context.bookingDate}T00:00:00`).toLocaleDateString(locale === 'vi' ? 'vi-VN' : 'en-US', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
    : t('Unavailable');
  const contextValid = validContext(context);

  return <main className="min-h-screen bg-cream px-4 py-8 sm:py-12">
    <form onSubmit={submit} noValidate className="mx-auto max-w-3xl space-y-5">
      <header className="mb-7">
        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-bronze">{t("Your appointment")}</p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight text-espresso sm:text-4xl">{t("Complete your booking")}</h1>
      </header>

      {(recoveryState !== 'none' || (error && errorKind === 'busy')) && <div ref={busyRef} className="rounded-2xl border border-nobed bg-nobed-soft p-5" aria-live="polite">
        {error && errorKind === 'busy' && <p role="alert" className="text-base font-semibold text-espresso">{t(error)}</p>}
        <h3 className="mt-1 font-semibold text-espresso">{t("Choose another time")}</h3>
        <p className="mt-1 text-sm text-ink-soft">{t("Your shop, date, courses, guests, and contact details are saved on this page.")}</p>
        {recoveryState === 'loading' && <p className="mt-3 text-sm">{t("Refreshing available times...")}</p>}
        {recoveryState === 'error' && <p role="alert" className="mt-3 text-sm text-booked-deep">{t("Could not refresh available times. Try again.")}</p>}
        {recoveryState === 'empty' && <p className="mt-3 text-sm text-espresso">
          {t(nearbyMode ? 'No free times nearby. Try another date from the schedule.' : 'No other matching times are available on this date.')}{' '}
          {context && <a className="font-semibold underline" href={`/dashboard?shopId=${context.shopId}`}>{t('Back to the schedule')}</a>}
        </p>}
        {recoveryState === 'ready' && <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:flex-wrap">{alternatives.map(option =>
          <button key={`${option.date}-${option.startTime}`} type="button" onClick={() => pickAlternative(option)}
            className="rounded-lg border border-bronze bg-ivory px-3 py-2 text-left text-sm font-semibold text-espresso hover:bg-bronze-soft">
            {option.suggested
              ? <>{dayLabel(option.date)} {option.startTime}–{option.endTime}{option.therapists?.length ? <span className="block text-xs font-normal text-ink-soft">{t('with {names}', { names: option.therapists.slice(0, 3).map(item => item.name).join(', ') })}</span> : null}</>
              : `${option.startTime}–${option.endTime}`}
          </button>)}</div>}
        <button type="button" onClick={() => void refreshAlternatives()} disabled={recoveryState === 'loading'}
          className="mt-4 text-sm font-semibold text-bronze-deep underline disabled:opacity-50">{t("Refresh available times")}</button>
      </div>}

      <section aria-labelledby="booking-summary" className="rounded-2xl border border-line bg-ivory p-5 sm:p-6">
        <h2 id="booking-summary" className="text-lg font-bold text-espresso">{t("Booking Summary")}</h2>
        <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-3">
          <div><dt className="text-ink-soft">{t("Shop")}</dt><dd className="mt-1 font-semibold text-espresso">{shop?.shopName || t('Unavailable')}</dd></div>
          <div><dt className="text-ink-soft">{t("Date")}</dt><dd className="mt-1 font-semibold text-espresso">{dateLabel}</dd></div>
          <div><dt className="text-ink-soft">{t("Appointment time")}</dt><dd className="mt-1 font-semibold text-espresso">{bookingTime || t('Unavailable')}</dd></div>
          <div><dt className="text-ink-soft">{t("Reserved duration")}</dt><dd className="mt-1 font-semibold text-espresso">{contextValid ? `${context.duration} ${t('min')}` : t('Unavailable')}</dd></div>
          <div><dt className="text-ink-soft">{t("Guests")}</dt><dd className="mt-1 font-semibold text-espresso">{contextValid ? context.numberOfPeople : t('Unavailable')}</dd></div>
          {context?.numberOfPeople === 1 && <div><dt className="text-ink-soft">{t("Therapist preference")}</dt><dd className="mt-1 font-semibold text-espresso">
            {specificTherapistId ? t('Selected therapist #{id}', { id: specificTherapistId }) : therapistGender ? t(`${therapistGender} therapist`) : t('Any therapist')}
          </dd></div>}
          {context && context.numberOfPeople > 1 && <div><dt className="text-ink-soft">{t("Therapist preference")}</dt><dd className="mt-1 font-semibold text-espresso">
            {pickedStaff.length ? t('{count} chosen, the rest assigned automatically', { count: pickedStaff.length }) : t('Assigned automatically')}
          </dd></div>}
        </dl>
        {staffList.length > 0 && <div className="mt-5 space-y-2">
          {staffList.map(item => <StaffSummary key={item.therapistId} staff={item} />)}
          {context && context.numberOfPeople > staffList.length && <p className="text-xs text-ink-soft">{t('The other {count} guests are assigned automatically.', { count: context.numberOfPeople - staffList.length })}</p>}
        </div>}
        {overCapacity && context && <div role="alert" className="mt-4 rounded-xl border border-nobed bg-nobed-soft p-4 text-sm text-espresso" data-testid="over-capacity">
          <p className="font-semibold">{t('This branch has {beds} beds, so at most {beds} guests can be served at the same time.', { beds: bedCount })}</p>
          <p className="mt-1">{t('Book {beds} guests now and the other {rest} guests at a later time.', { beds: bedCount, rest: context.numberOfPeople - bedCount })}</p>
          <a className="mt-2 inline-block font-semibold underline" href={`/dashboard?shopId=${context.shopId}&people=${bedCount}&date=${context.bookingDate}`}>{t('Choose a time for {count} guests', { count: bedCount })}</a>
        </div>}
        {slotError && <p id="slot-error" className="mt-4 rounded-lg bg-booked-soft p-3 text-sm text-booked-deep">
          {t(slotError.key, slotError.values)} {context && <a className="underline" href={`/dashboard?shopId=${context.shopId}`}>{t('Change services and time')}</a>}
        </p>}
      </section>

      {beds && beds.length > 0 && <section aria-labelledby="choose-bed" className="rounded-2xl border border-line bg-ivory p-5 sm:p-6">
        <h2 id="choose-bed" className="text-lg font-bold text-espresso">{t('Choose your bed')}</h2>
        <p className="mt-1 text-sm text-ink-soft">{t('Beds are assigned automatically if you choose none.')}</p>
        <ul className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {beds.map(bed => {
            const picked = pickedBeds.includes(bed.bedId);
            return <li key={bed.bedId}><button type="button" aria-pressed={picked} disabled={!bed.isAvailable}
              onClick={() => { setBedNotice(false); toggleBed(bed.bedId); }}
              className={`w-full rounded-xl border px-3 py-3 text-left text-sm transition-colors ${!bed.isAvailable
                ? 'cursor-not-allowed border-booked/30 bg-booked-soft text-booked-deep'
                : picked ? 'border-bronze bg-bronze-soft text-espresso shadow-sm' : 'border-free/40 bg-free-soft text-espresso hover:border-bronze'}`}>
              <span className="block font-semibold">{bed.name}</span>
              <span className="block text-xs">{t(!bed.isAvailable ? 'Taken' : picked ? 'Chosen' : 'Free')}</span>
            </button></li>;
          })}
        </ul>
        {bedNotice && <p role="status" className="mt-3 rounded-lg bg-nobed-soft p-3 text-sm text-espresso">{t('Some beds you chose are no longer free at this time and were removed.')}</p>}
        {context && freeBeds < context.numberOfPeople && !overCapacity && <p role="status" className="mt-3 rounded-lg bg-nobed-soft p-3 text-sm text-espresso">
          {t('Only {free} beds are free at this time for {guests} guests. Choose another time or fewer guests.', { free: freeBeds, guests: context.numberOfPeople })}
        </p>}
      </section>}

      <section aria-labelledby="choose-therapist" className="rounded-2xl border border-line bg-ivory p-5 sm:p-6">
        <h2 id="choose-therapist" className="text-lg font-bold text-espresso">{t('Choose your therapist')}</h2>
        <fieldset className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-espresso">
          <legend className="sr-only">{t('Therapist preference')}</legend>
          <label className="flex cursor-pointer items-center gap-2"><input type="radio" name="staff-mode" checked={staffMode === 'any'}
            onChange={() => { setStaffMode('any'); setPickedStaff([]); setStaffNotice(false); }} />{t('Any qualified therapist')}</label>
          <label className="flex cursor-pointer items-center gap-2"><input type="radio" name="staff-mode" checked={staffMode === 'choose'}
            onChange={() => setStaffMode('choose')} />{t('Choose someone')}</label>
          {context?.numberOfPeople === 1 && staffMode === 'any' && <select aria-label={t('Gender preference')} value={genderPref ?? ''}
            onChange={event => setGenderPref(event.target.value === 'Male' || event.target.value === 'Female' ? event.target.value : undefined)}
            className="h-9 rounded-md border border-line bg-white px-2 text-sm text-espresso">
            <option value="">{t('All genders')}</option><option value="Female">{t('Female therapist')}</option><option value="Male">{t('Male therapist')}</option>
          </select>}
        </fieldset>
        {staffMode === 'choose' && context && <div className="mt-4">
          {!staffCourseKey ? <p className="text-sm text-ink-soft">{t('Choose your courses first to see which therapists are free.')}</p>
            : staffError ? <p role="alert" className="text-sm text-booked-deep">{t('Could not check who is free.')} <button type="button" className="font-semibold underline" onClick={() => setStaffRefresh(value => value + 1)}>{t('Try again')}</button></p>
            : freeStaff === null ? <p className="text-sm text-ink-soft">{t('Checking who is free at this time...')}</p>
            : <>
              <p className="text-sm text-ink-soft" aria-live="polite">{t('{chosen} of {max} chosen. Guests without a choice get a therapist automatically.', { chosen: pickedStaff.length, max: context.numberOfPeople })}</p>
              {staffNotice && <p role="status" className="mt-3 rounded-lg bg-nobed-soft p-3 text-sm text-espresso">{t('Some chosen therapists are busy at this time and were removed from your choice.')}</p>}
              {freeStaff.length === 0 && <p className="mt-3 rounded-lg bg-booked-soft p-3 text-sm text-booked-deep">{t('Nobody is free at this time. Choose another time.')}</p>}
              <ul className="mt-3 grid gap-3 sm:grid-cols-2">
                {staffCards.map(item => {
                  const picked = pickedStaff.includes(item.therapistId);
                  const busy = !freeStaff.includes(item.therapistId);
                  const full = !picked && context.numberOfPeople > 1 && pickedStaff.length >= context.numberOfPeople;
                  const subtitle = staffSubtitle(item, t);
                  return <li key={item.therapistId}><button type="button" aria-pressed={picked} disabled={busy || full}
                    aria-describedby={busy ? `staff-busy-${item.therapistId}` : undefined} title={busy ? t('Busy at this time') : undefined}
                    onClick={() => toggleStaff(item.therapistId)}
                    className={`flex w-full items-center gap-3 rounded-xl border p-3 text-left text-sm transition-colors ${busy
                      ? 'cursor-not-allowed border-booked/30 bg-booked-soft text-booked-deep opacity-70'
                      : picked ? 'border-bronze bg-bronze-soft shadow-sm' : 'border-free/40 bg-free-soft hover:border-bronze'} ${full ? 'opacity-50' : ''}`}>
                    <StaffAvatar staff={item} size={48} />
                    <span className="min-w-0">
                      <span className="block truncate font-semibold text-espresso">{item.name}</span>
                      {subtitle && <span className="block truncate text-xs text-ink-soft">{subtitle}</span>}
                      {busy ? <span id={`staff-busy-${item.therapistId}`} className="block text-xs font-medium">{t('Busy at this time')}</span>
                        : <span className="block text-xs font-medium text-bronze-deep">{t(picked ? 'Selected' : 'Select')}</span>}
                    </span>
                  </button></li>;
                })}
              </ul>
            </>}
        </div>}
      </section>

      {context?.selectedCourses === undefined && <section aria-labelledby="select-courses" className="rounded-2xl border border-line bg-ivory p-5 sm:p-6">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="select-courses" className="text-lg font-bold text-espresso">{t("Select Courses")}</h2>
          <span className="text-xs font-semibold text-bronze">{t("Required")}</span>
        </div>
        <p className="mt-1 text-sm text-ink-soft">{t("Choose one duration per course. Your choices apply to each guest.")}</p>
        {loading && contextValid && <p className="mt-4 text-sm text-ink-soft">{t("Loading courses...")}</p>}
        {!loading && !loadError && !courses.some(course => course.courseType === 'main') && <p className="mt-4 text-sm text-booked-deep">{t("No main courses are available at this shop.")}</p>}
        {loadError && <p role="alert" className="mt-4 text-sm text-booked-deep">{t(loadError)}</p>}
        <div className="mt-5 space-y-4">
          {courses.map(course => <div key={course.courseId} className="rounded-xl border border-line p-4">
            <h3 className="font-semibold text-espresso">{course.courseName}</h3>
            <p className="text-xs text-ink-soft">{t(course.courseType === 'addon' ? 'Optional add-on' : 'Main course')}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {bookableOptions(course).map(option => {
                const active = selected[course.courseId]?.duration === option.duration && selected[course.courseId]?.price === option.price;
                return <button key={`${option.duration}-${option.price}`} type="button" aria-pressed={active}
                  aria-label={t('{course}, {duration} minutes, {price}', { course: course.courseName, duration: option.duration, price: formatPrice(option.price, locale) })}
                  onClick={() => choose(course.courseId, option)}
                  className={`min-w-32 rounded-lg border px-3 py-2 text-left text-sm transition-colors ${active
                    ? 'border-bronze bg-bronze-soft text-espresso shadow-sm'
                    : 'border-line bg-white text-espresso hover:border-bronze'}`}>
                  <span className="block font-semibold">{option.duration} {t("min")}</span>
                  <span className="block text-xs">{formatPrice(option.price, locale)}</span>
                </button>;
              })}
            </div>
          </div>)}
        </div>
        <div className="mt-5 rounded-xl bg-cream p-4 text-sm text-espresso" aria-live="polite">
          <div className="flex flex-wrap justify-between gap-2"><span>{t("Selected duration")}</span><strong>{totalDuration} {t("min")}</strong></div>
          <div className="mt-1 flex flex-wrap justify-between gap-2"><span>{t("Remaining duration")}</span><strong className={remaining < 0 ? 'text-booked-deep' : 'text-bronze-deep'}>{remaining} {t("min")}</strong></div>
          <div className="mt-2 flex flex-wrap justify-between gap-2 border-t border-line pt-2"><span>{t("Total price")}{context && context.numberOfPeople > 1 ? t(' for {people} guests', { people: context.numberOfPeople }) : ''}</span><strong>{formatPrice(totalPrice, locale)}</strong></div>
        </div>
        {chosenMain.length === 0 ? <p className="mt-3 text-sm text-booked-deep">{t("Select at least one main course.")}</p>
          : remaining !== 0 ? <p className="mt-3 text-sm text-booked-deep">{remaining > 0 ? t('Select {minutes} more minutes to match your reserved duration.', { minutes: remaining }) : t('Remove {minutes} minutes to match your reserved duration.', { minutes: Math.abs(remaining) })}</p>
          : <p className="mt-3 text-sm text-bronze-deep">{t("Your courses fill the reserved duration exactly.")}</p>}
      </section>}

      <section aria-labelledby="customer-information" className="rounded-2xl border border-line bg-ivory p-5 sm:p-6">
        <h2 id="customer-information" className="text-lg font-bold text-espresso">{t("Customer Information")}</h2>
        <div className="mt-4 space-y-4">
          <div><label htmlFor="booking-phone" className="block text-sm font-semibold text-espresso">{t("Phone Number")} <span className="text-bronze">*</span></label>
            <div className="mt-2 flex flex-wrap items-center gap-3">
              <input id="booking-phone" type="tel" autoComplete="tel" inputMode="tel" value={phone} onChange={event => { setPhone(event.target.value); setOtpSent(false); setOtpError(''); setOtpNotice(''); }} onBlur={() => setPhoneTouched(true)}
                aria-invalid={showPhoneError} aria-describedby="phone-help" placeholder="090 1234 567"
                className={`w-full rounded-lg border bg-white px-3 py-3 text-espresso sm:max-w-sm ${showPhoneError ? 'border-booked' : 'border-line'}`} />
              {isPhoneVerified ? (
                <span className="inline-flex items-center rounded-full bg-bronze-soft px-3 py-1 text-xs font-semibold text-bronze-deep">
                  {t('Phone verified')}
                </span>
              ) : (
                <button
                  type="button"
                  onClick={handleSendOtp}
                  disabled={!phoneValid || otpLoading}
                  className="rounded-lg border border-espresso px-4 py-3 text-sm font-semibold text-espresso transition-colors hover:bg-cream disabled:cursor-not-allowed disabled:border-line disabled:text-ink-soft"
                >
                  {otpLoading ? t('Sending...') : (otpSent ? t('Resend code') : t('Verify phone'))}
                </button>
              )}
            </div>
            <p id="phone-help" className={`mt-1 text-xs ${showPhoneError ? 'text-booked-deep' : 'text-ink-soft'}`}>{showPhoneError && phoneError ? t(phoneError.key, phoneError.values) : t('Required for your booking confirmation.')}</p>
            {otpNotice && !isPhoneVerified && <p className="mt-2 text-xs text-bronze-deep">{otpNotice}</p>}
            {otpError && !isPhoneVerified && <p role="alert" className="mt-2 text-xs text-booked-deep">{otpError}</p>}
            {otpSent && !isPhoneVerified && (
              <div className="mt-3 flex flex-wrap items-center gap-3 rounded-xl border border-line bg-cream p-3">
                <label htmlFor="booking-otp-code" className="sr-only">{t('Verification code')}</label>
                <input
                  id="booking-otp-code"
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  value={otpCode}
                  onChange={event => setOtpCode(event.target.value.replace(/\D/g, '').slice(0, 6))}
                  placeholder={t('6-digit code')}
                  className="w-40 rounded-lg border border-line bg-white px-3 py-2 text-center font-mono tracking-widest text-espresso"
                />
                <button
                  type="button"
                  onClick={handleVerifyOtp}
                  disabled={otpLoading || otpCode.trim().length !== 6}
                  className="rounded-lg bg-espresso px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-espresso-2 disabled:cursor-not-allowed disabled:bg-line disabled:text-ink-soft"
                >
                  {otpLoading ? t('Verifying...') : t('Confirm code')}
                </button>
              </div>
            )}
          </div>
          <div><label htmlFor="booking-notes" className="block text-sm font-semibold text-espresso">{t("Special Requests")} <span className="font-normal text-ink-soft">{t("(optional)")}</span></label>
            <textarea id="booking-notes" rows={3} value={notes} onChange={event => setNotes(event.target.value)} placeholder={t("Anything we should know?")}
              className="mt-2 w-full rounded-lg border border-line bg-white px-3 py-3 text-espresso" /></div>
        </div>
        <div aria-labelledby="final-summary" className="mt-6 border-t border-line pt-5">
          <h2 id="final-summary" className="text-lg font-bold text-espresso">{t("Final booking summary")}</h2>
          {chosen.length ? <ul className="mt-4 divide-y divide-line border-y border-line text-sm">
            {chosen.map(item => <li key={item.course.courseId} className="flex flex-wrap justify-between gap-2 py-3 text-espresso">
              <span>{item.course.courseName} · {item.duration} {t("min")}</span><strong>{formatPrice(item.price, locale)}{context && context.numberOfPeople > 1 ? t(' per guest') : ''}</strong>
            </li>)}
          </ul> : <p className="mt-3 text-sm text-ink-soft">{t("No courses selected yet.")}</p>}
          <dl className="mt-4 grid grid-cols-2 gap-3 text-sm text-espresso">
            <div><dt className="text-ink-soft">{t("Total duration")}</dt><dd className="font-semibold">{totalDuration} {t("min")}</dd></div>
            <div><dt className="text-ink-soft">{t("Original price")}</dt><dd className="font-semibold">{formatPrice(quote ? quote.originalAmount : totalPrice, locale)}</dd></div>
            {quote && (
              <>
                <div><dt className="text-ink-soft">{t("Loyalty rank")}</dt><dd className="font-semibold">{quote.loyaltyRank}</dd></div>
                <div><dt className="text-ink-soft">{t("Member discount")}</dt><dd className="font-semibold text-bronze-deep">{quote.discountPercent > 0 ? `${quote.discountPercent}% (-${formatPrice(quote.discountAmount, locale)})` : '0%'}</dd></div>
                <div><dt className="text-ink-soft">{t("Final price")}</dt><dd className="font-bold text-espresso">{formatPrice(quote.finalAmount, locale)}</dd></div>
              </>
            )}
            <div><dt className="text-ink-soft">{t("Phone Number")}</dt><dd className="font-semibold">{phone.trim() || t('Not provided')}</dd></div>
            <div><dt className="text-ink-soft">{t("Special Requests")}</dt><dd className="font-semibold whitespace-pre-wrap">{notes.trim() || t('None')}</dd></div>
          </dl>
          {quoteLoading && <p className="mt-2 text-xs text-ink-soft">{t('Calculating loyalty discount...')}</p>}
          {!isPhoneVerified && phoneValid && <p className="mt-3 text-sm text-bronze-deep">{t('Verify your phone number to apply your loyalty discount and confirm booking.')}</p>}
          {!contextValid && <p role="alert" className="mt-4 text-sm text-booked-deep">{t("Booking details are incomplete. Please select a slot again.")}</p>}
          {contextValid && context?.selectedCourses !== undefined && !loading && (chosenMain.length === 0 || chosen.length !== context.selectedCourses.length || remaining !== 0) &&
            <p role="alert" className="mt-4 text-sm text-booked-deep">{t('A selected course or price is no longer available. Choose your services and time again.')} <a className="underline" href={`/dashboard?shopId=${context.shopId}`}>{t('Change services and time')}</a></p>}
          {!loading && contextValid && !shop?.shopName && !loadError && <p role="alert" className="mt-4 text-sm text-booked-deep">{t("Shop information is unavailable.")}</p>}
          {!loading && shop?.status === 'Closed' && <p role="alert" className="mt-4 text-sm text-booked-deep">{t("This shop is closed. Choose another shop.")}</p>}
          {!phoneValid && <p className="mt-4 text-sm text-ink-soft">{t("Enter a valid phone number to confirm.")}</p>}
          <fieldset className="mt-5 border-t border-line pt-4">
            <legend className="mb-2 text-sm font-semibold text-espresso">{t('Payment method')}</legend>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-3 text-sm transition-colors ${paymentMethod === 'QR' ? 'border-bronze bg-bronze-soft' : 'border-line bg-white'}`}>
                <input type="radio" name="checkout-payment-method" value="QR" checked={paymentMethod === 'QR'} onChange={() => setPaymentMethod('QR')} className="mt-1" />
                <div>
                  <span className="block font-semibold text-espresso">{t('Scan QR code')}</span>
                  <span className="block text-xs text-ink-soft">{t('Complete simulated QR payment during checkout')}</span>
                </div>
              </label>
              <label className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-3 text-sm transition-colors ${paymentMethod === 'PAY_AT_COUNTER' ? 'border-bronze bg-bronze-soft' : 'border-line bg-white'}`}>
                <input type="radio" name="checkout-payment-method" value="PAY_AT_COUNTER" checked={paymentMethod === 'PAY_AT_COUNTER'} onChange={() => setPaymentMethod('PAY_AT_COUNTER')} className="mt-1" />
                <div>
                  <span className="block font-semibold text-espresso">{t('Pay at counter')}</span>
                  <span className="block text-xs text-ink-soft">{t('Confirm now and pay cash at the spa')}</span>
                </div>
              </label>
            </div>
          </fieldset>
          {error && errorKind === 'error' && <p role="alert" className="mt-4 rounded-lg bg-booked-soft p-3 text-sm text-booked-deep">{t(error)}</p>}
          <button type="submit" disabled={!ready || submitting}
            className="mt-5 w-full rounded-xl bg-espresso px-5 py-3 font-semibold text-white transition-colors hover:bg-espresso-2 disabled:cursor-not-allowed disabled:bg-line disabled:text-ink-soft sm:w-auto">
            {t(submitting ? 'Confirming...' : 'Confirm Booking')}
          </button>
        </div>
      </section>
    </form>
  </main>;
}
