'use client';

import { useCallback, useEffect, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import { normalizePhone, validatePhone } from '@/lib/validation';
import type { CustomerProfile } from '@/types';

const field = 'rounded-xl border border-line bg-white px-3 py-2 text-espresso';
const button = 'rounded-full border border-bronze px-4 py-2 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft disabled:opacity-50';

/** The phone numbers that share one membership, with a form to add another one by code. */
export default function LinkedPhones({ phone, onLinked }: { phone: string; onLinked?: () => void }) {
  const { t } = useLocale();
  const [profile, setProfile] = useState<CustomerProfile | null>(null);
  const [adding, setAdding] = useState(false);
  const [other, setOther] = useState('');
  const [code, setCode] = useState('');
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const load = useCallback(async () => {
    // Membership extras never block the bookings below them.
    try { setProfile((await api.profile.get(phone)).data); } catch { setProfile(null); }
  }, [phone]);

  // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch; load() sets state after the await
  useEffect(() => { void load(); }, [load]);

  if (!profile) return null;
  const full = profile.phones.length >= profile.maxPhones;

  async function sendCode(event: React.FormEvent) {
    event.preventDefault();
    const normalized = normalizePhone(other);
    const invalid = validatePhone(normalized);
    if (invalid) { setError(t(invalid.key, invalid.values)); return; }
    setBusy(true); setError(''); setMessage('');
    try {
      await api.bookings.requestAccessCode(normalized);
      setSentTo(normalized);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not send the code. Please try again.');
    } finally { setBusy(false); }
  }

  async function confirm(event: React.FormEvent) {
    event.preventDefault();
    if (!sentTo) return;
    setBusy(true); setError('');
    try {
      await api.profile.link(sentTo, code.trim());
      setMessage('Phone number linked.');
      setAdding(false); setSentTo(null); setOther(''); setCode('');
      await load();
      onLinked?.();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not link this phone number.');
    } finally { setBusy(false); }
  }

  return (
    <section aria-label={t('Linked phone numbers')} data-testid="linked-phones" className="mb-8 rounded-3xl border border-line bg-ivory p-6 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-semibold text-espresso">{t('Linked phone numbers')}</h2>
          <p className="text-sm text-ink-soft">{t('Linked numbers share one membership: Reward Points, rank and bookings.')}</p>
        </div>
        {!full && !adding && <button type="button" className={button} onClick={() => { setAdding(true); setMessage(''); }}>{t('Link another number')}</button>}
      </div>
      <ul className="mt-3 flex flex-wrap gap-2">
        {profile.phones.map(item => <li key={item.phoneNumber} className="rounded-full bg-cream px-3 py-1 text-sm text-espresso">
          {item.phoneNumber}{item.isOwner ? ` · ${t('Main number')}` : ''}
        </li>)}
      </ul>

      {adding && !sentTo && <form onSubmit={sendCode} className="mt-4 flex flex-wrap items-end gap-3">
        <label className="text-sm font-medium text-espresso">{t('Phone number to link')}
          <input className={`${field} ml-2`} inputMode="tel" value={other} onChange={e => setOther(e.target.value)} required />
        </label>
        <button type="submit" className={button} disabled={busy}>{t('Send code')}</button>
        <button type="button" className="text-sm text-ink-soft underline" onClick={() => { setAdding(false); setError(''); }}>{t('Cancel')}</button>
      </form>}
      {adding && sentTo && <form onSubmit={confirm} className="mt-4 flex flex-wrap items-end gap-3">
        <label className="text-sm font-medium text-espresso">{t('Code sent to {phone}', { phone: sentTo })}
          <input className={`${field} ml-2 w-32`} inputMode="numeric" maxLength={6} value={code} onChange={e => setCode(e.target.value)} required />
        </label>
        <button type="submit" className={button} disabled={busy || code.trim().length !== 6}>{t('Link number')}</button>
        <button type="button" className="text-sm text-ink-soft underline" onClick={() => { setSentTo(null); setCode(''); setError(''); }}>{t('Back')}</button>
      </form>}

      {message && <p role="status" className="mt-3 text-sm text-espresso">{t(message)}</p>}
      {error && <p role="alert" className="mt-3 text-sm text-booked-deep">{t(error)}</p>}
    </section>
  );
}
