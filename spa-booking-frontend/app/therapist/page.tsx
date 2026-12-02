'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import RequireAuth from '@/components/RequireAuth';
import TherapistSidebar from '@/components/TherapistSidebar';
import { api } from '@/lib/api';
import { localDateStr } from '@/lib/dates';
import { statusBadgeClass } from '@/lib/bookingStatus';

function TherapistDashboard() {
  const { t } = useLocale();
  const router = useRouter();
  const today = localDateStr();

  const [appointments, setAppointments] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.therapist.getBookings({ dateFrom: today, dateTo: today }).then(res => {
      setAppointments(res.data?.data || res.data || []);
    }).catch(() => {}).finally(() => setLoading(false));
  }, []);

  return (
    <div className="flex">
      <TherapistSidebar />
      <main className="flex-1 bg-cream p-6 sm:p-10">
        <h1 className="mb-1 font-display text-3xl font-semibold text-espresso">{t("Today's Appointments")}</h1>
        <p className="mb-8 text-ink-soft">{today}</p>

        {loading ? <div className="text-ink-soft">{t("Loading...")}</div> : appointments.length === 0 ? (
          <div className="rounded-3xl border border-line bg-ivory p-8 text-center text-ink-soft">{t("No appointments today.")}</div>
        ) : (
          <div className="space-y-4">
            {appointments.map(b => (
              <div key={b.bookingId} className="rounded-3xl border border-line bg-ivory p-5 shadow-sm">
                <div className="flex items-start justify-between gap-3">
                  <div className="font-display text-lg font-semibold text-espresso">{b.startTime}–{b.endTime} · #{b.bookingCode}</div>
                  <span className={`rounded-full px-3 py-1 text-xs font-medium ${statusBadgeClass(b.status)}`}>{t(b.status)}</span>
                </div>
                <div className="mt-1 text-sm text-ink-soft">{t("Phone:")} {b.phoneNumber}</div>
                <button
                  onClick={() => router.push(`/bookings/${b.bookingId}`)}
                  className="mt-3 text-sm font-medium text-bronze-deep underline underline-offset-4"
                >
                  {t("View details")}</button>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

export default function Page() {
  return (
    <RequireAuth allowedRoles={['therapist']}>
      <TherapistDashboard />
    </RequireAuth>
  );
}
