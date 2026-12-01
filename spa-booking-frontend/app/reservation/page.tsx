'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { Suspense } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import BookingForm, { type RetargetRequest } from '@/components/booking/BookingForm';

function ReservationForm() {
  const params = useSearchParams();
  const router = useRouter();
  let selectedCourses: { courseId: number; duration: number; price: number }[] | undefined;
  if (params.has('selectedCourses')) {
    try {
      const parsed = JSON.parse(params.get('selectedCourses') || '');
      selectedCourses = Array.isArray(parsed) ? parsed : [];
    } catch { selectedCourses = []; }
  }
  const context = {
    shopId: Number(params.get('shopId')),
    bookingDate: params.get('date') || '',
    startTime: params.get('time') || '',
    duration: Number(params.get('duration')),
    numberOfPeople: Number(params.get('people')),
    selectedCourses,
    therapistId: Number(params.get('people')) === 1 && params.get('therapistId') ? Number(params.get('therapistId')) : undefined,
    therapistIds: Number(params.get('people')) > 1 && params.has('therapistIds')
      ? (params.get('therapistIds') || '').split(',').map(Number) : undefined,
    bedIds: params.has('bedIds') ? (params.get('bedIds') || '').split(',').map(Number) : undefined,
    remaining: params.get('remaining') ? Number(params.get('remaining')) : undefined,
    therapistGender: Number(params.get('people')) === 1 && ['Male', 'Female'].includes(params.get('therapistGender') || '')
      ? params.get('therapistGender') as 'Male' | 'Female' : undefined,
  };

  function rememberBooking(startTime: string) {
    try {
      const recent = JSON.parse(localStorage.getItem('recentBookings') || '[]');
      if (!Array.isArray(recent)) return;
      recent.push({ shopId: context.shopId, date: context.bookingDate, startTime, duration: context.duration });
      localStorage.setItem('recentBookings', JSON.stringify(recent.slice(-20)));
    } catch { /* Recent bookings are optional. */ }
  }

  // Point the form at another free time; a chosen therapist is kept only if they are free at the new time.
  function retarget(target: RetargetRequest) {
    const next = new URLSearchParams(params.toString());
    next.set('date', target.date);
    next.set('time', target.startTime);
    if (context.therapistId && !target.therapistIds.includes(context.therapistId)) next.delete('therapistId');
    if (context.therapistIds && !context.therapistIds.every(id => target.therapistIds.includes(id))) next.delete('therapistIds');
    router.replace(`/reservation?${next.toString()}`);
  }

  return <BookingForm context={context} onConfirmed={rememberBooking} onRetarget={retarget} />;
}

export default function ReservationPage() {
  const { t } = useLocale();
  return <Suspense fallback={<div className="min-h-screen bg-cream p-8 text-ink-soft">{t("Loading booking...")}</div>}><ReservationForm /></Suspense>;
}
