'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import RequireAuth from '@/components/RequireAuth';
import TherapistSidebar from '@/components/TherapistSidebar';
import { api } from '@/lib/api';
import { statusBadgeClass } from '@/lib/bookingStatus';

function TherapistBookings() {
  const { t } = useLocale();
  const router = useRouter();
  const [bookings, setBookings] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = async () => {
    try {
      const res = await api.therapist.getBookings();
      setBookings(res.data?.data || res.data || []);
    } catch (e: any) { setError(e.message); } finally { setLoading(false); }
  };

  useEffect(() => { load(); }, []);

  const handleAction = async (id: number, action: 'checkin' | 'checkout') => {
    try {
      if (action === 'checkin') await api.therapist.checkinBooking(id);
      if (action === 'checkout') await api.therapist.checkoutBooking(id);
      load();
    } catch (e: any) { setError(e.message); }
  };

  return (
    <div className="flex">
      <TherapistSidebar />
      <main className="flex-1 bg-cream p-6 sm:p-10">
        <h1 className="mb-8 font-display text-3xl font-semibold text-espresso">{t("My Bookings")}</h1>
        {error && <div role="alert" className="mb-4 rounded-2xl border border-booked/30 bg-booked-soft p-3 text-sm text-booked-deep">{t(error)}</div>}

        {loading ? <div className="text-ink-soft">{t("Loading...")}</div> : bookings.length === 0 ? (
          <div className="rounded-3xl border border-line bg-ivory p-8 text-center text-ink-soft">{t("No bookings assigned.")}</div>
        ) : (
          <div className="space-y-4">
            {bookings.map(b => (
              <div key={b.bookingId} className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-line bg-ivory p-5 shadow-sm">
                <div className="min-w-0 flex-1 cursor-pointer" onClick={() => router.push(`/bookings/${b.bookingId}`)}>
                  <div className="font-display text-lg font-semibold text-espresso">#{b.bookingCode}</div>
                  <div className="text-sm text-ink-soft">{b.bookingDate} · {b.startTime}–{b.endTime} · {b.phoneNumber}</div>
                </div>
                <span className={`rounded-full px-3 py-1 text-xs font-medium ${statusBadgeClass(b.status)}`}>{t(b.status)}</span>
                <div className="flex gap-2">
                  {b.status === 'Booked' && (
                    <button onClick={() => handleAction(b.bookingId, 'checkin')} className="rounded-full bg-bronze px-5 py-2 text-xs font-semibold text-white transition-colors hover:bg-bronze-deep">{t("Start")}</button>
                  )}
                  {b.status === 'CheckedIn' && (
                    <button onClick={() => handleAction(b.bookingId, 'checkout')} className="rounded-full bg-bronze px-5 py-2 text-xs font-semibold text-white transition-colors hover:bg-bronze-deep">{t("Complete")}</button>
                  )}
                </div>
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
      <TherapistBookings />
    </RequireAuth>
  );
}
