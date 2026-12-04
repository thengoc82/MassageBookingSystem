'use client';
import { useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';
import type { CustomerProfile } from '@/types';

const field = 'rounded-lg border border-line bg-white px-3 py-2 text-espresso';
const primary = 'rounded-full bg-bronze px-4 py-2 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50';
const secondary = 'rounded-full border border-bronze px-4 py-2 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft disabled:opacity-50';

function AdminProfiles() {
  const { t } = useLocale();
  const [phone, setPhone] = useState('');
  const [searched, setSearched] = useState('');
  const [profile, setProfile] = useState<CustomerProfile | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function lookup(number: string) {
    const clean = number.replace(/[\s.-]/g, '');
    if (!clean) { setError('Enter a phone number.'); return; }
    setBusy(true); setError('');
    try {
      setProfile((await api.admin.getProfile(clean)).data);
      setSearched(clean);
    } catch (cause) {
      setProfile(null);
      setError(cause instanceof Error ? cause.message : 'Something went wrong. Please try again.');
    } finally { setBusy(false); }
  }

  async function unlink(number: string) {
    if (!window.confirm(t('Unlink {phone}? Its points and bookings stay with it.', { phone: number }))) return;
    setBusy(true); setError(''); setNotice('');
    try {
      await api.admin.unlinkPhone(number);
      setNotice('Phone unlinked.');
      setBusy(false);
      await lookup(searched);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Something went wrong. Please try again.');
      setBusy(false);
    }
  }

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="flex-1 space-y-6 p-8">
        <header>
          <h1 className="text-3xl font-bold text-espresso">{t('Linked phones')}</h1>
          <p className="mt-1 text-sm text-ink-soft">{t('Look up a phone number to see which numbers share its profile, and unlink one by its number.')}</p>
        </header>
        {error && <div role="alert" className="rounded-lg border border-booked/30 bg-booked-soft p-3 text-booked-deep">{t(error)}</div>}
        {notice && <div role="status" className="rounded-lg border border-line bg-ivory p-3 text-espresso">{t(notice)}</div>}

        <form onSubmit={e => { e.preventDefault(); setNotice(''); void lookup(phone); }} className="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-ivory p-4" aria-label={t('Look up')}>
          <label className="text-sm">{t('Phone number')}<br />
            <input className={field} inputMode="tel" value={phone} onChange={e => setPhone(e.target.value)} required />
          </label>
          <button type="submit" className={primary} disabled={busy}>{t('Look up')}</button>
        </form>

        {profile && <section className="space-y-2" data-testid="profile">
          {profile.phones.length < 2 && <p className="text-ink-soft">{t('This number is not linked to any other phone.')}</p>}
          {profile.phones.map(item => <div key={item.phoneNumber} className="flex items-center justify-between gap-3 rounded-lg border border-line bg-ivory p-3">
            <div className="font-semibold text-espresso">{item.phoneNumber}{item.isOwner && <span className="ml-2 text-xs font-normal text-ink-soft">{t('Main number')}</span>}</div>
            {profile.phones.length > 1 && <button type="button" className={secondary} disabled={busy} onClick={() => void unlink(item.phoneNumber)}>{t('Unlink')}</button>}
          </div>)}
        </section>}
      </main>
    </div>
  );
}

export default function Page() {
  return <RequireAuth allowedRoles={['admin']}><AdminProfiles /></RequireAuth>;
}
