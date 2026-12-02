'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState } from 'react';
import RequireAuth from '@/components/RequireAuth';
import TherapistSidebar from '@/components/TherapistSidebar';
import { api } from '@/lib/api';
import { localDateStr } from '@/lib/dates';
import { statusBadgeClass } from '@/lib/bookingStatus';

const inputClass = 'w-full rounded-xl border border-line bg-white px-4 py-2.5 text-sm text-espresso';

function TherapistSchedule() {
  const { t } = useLocale();
  const [dateFrom, setDateFrom] = useState(localDateStr());
  const [dateTo, setDateTo] = useState(localDateStr());
  const [schedule, setSchedule] = useState<any[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState('');

  const load = async () => {
    setError('');
    try {
      const res = await api.therapist.getSchedule(dateFrom, dateTo);
      setSchedule(res.data?.schedule || res.data || []);
    } catch (e: any) { setError(e.message); }
    setLoaded(true);
  };

  return (
    <div className="flex">
      <TherapistSidebar />
      <main className="flex-1 bg-cream p-6 sm:p-10">
        <h1 className="mb-8 font-display text-3xl font-semibold text-espresso">{t("My Schedule")}</h1>

        <div className="mb-8 grid items-end gap-4 rounded-3xl border border-line bg-ivory p-6 shadow-sm md:grid-cols-3">
          <div>
            <label htmlFor="schedule-from" className="mb-1.5 block text-sm font-medium text-espresso">{t("From")}</label>
            <input id="schedule-from" type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)} className={inputClass} />
          </div>
          <div>
            <label htmlFor="schedule-to" className="mb-1.5 block text-sm font-medium text-espresso">{t("To")}</label>
            <input id="schedule-to" type="date" value={dateTo} onChange={e => setDateTo(e.target.value)} className={inputClass} />
          </div>
          <button onClick={load} className="rounded-full bg-bronze py-3 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep">{t("View Schedule")}</button>
        </div>

        {error && <div role="alert" className="mb-4 rounded-2xl border border-booked/30 bg-booked-soft p-3 text-sm text-booked-deep">{t(error)}</div>}

        {loaded && (
          schedule.length === 0 ? <div className="rounded-3xl border border-line bg-ivory p-8 text-center text-ink-soft">{t("No bookings in this range.")}</div> : (
            <div className="space-y-3">
              {schedule.map((b: any, i: number) => (
                <div key={i} className="rounded-3xl border border-line bg-ivory p-5 shadow-sm">
                  <div className="flex items-start justify-between gap-3">
                    <div className="font-display text-lg font-semibold text-espresso">{b.date} · {b.startTime}–{b.endTime}</div>
                    <span className={`rounded-full px-3 py-1 text-xs font-medium ${statusBadgeClass(b.status)}`}>{t(b.status)}</span>
                  </div>
                  <div className="mt-1 text-sm text-ink-soft">#{b.bookingCode} · {b.customerPhone}</div>
                </div>
              ))}
            </div>
          )
        )}
      </main>
    </div>
  );
}

export default function Page() {
  return (
    <RequireAuth allowedRoles={['therapist']}>
      <TherapistSchedule />
    </RequireAuth>
  );
}
