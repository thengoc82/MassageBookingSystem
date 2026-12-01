'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import BookingForm from '@/components/booking/BookingForm';

function ReservationForm() {
  const params = useSearchParams();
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

  return <BookingForm context={context} onConfirmed={rememberBooking} />;
}

export default function ReservationPage() {
  const { t } = useLocale();
  return <Suspense fallback={<div className="min-h-screen bg-mist p-8 text-ink-soft">{t("Loading booking...")}</div>}><ReservationForm /></Suspense>;
}
