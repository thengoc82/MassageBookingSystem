'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useEffect } from 'react';
import RequireAuth from '@/components/RequireAuth';
import TherapistSidebar from '@/components/TherapistSidebar';
import { api } from '@/lib/api';

const inputClass = 'w-full rounded-xl border border-line bg-white px-4 py-2.5 text-sm text-espresso';

function TherapistProfile() {
  const { t } = useLocale();
  const [profile, setProfile] = useState<any>(null);
  const [phoneNumber, setPhoneNumber] = useState('');
  const [password, setPassword] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    api.therapist.getProfile().then(res => {
      setProfile(res.data);
      setPhoneNumber(res.data.phoneNumber || '');
    }).catch((e: any) => setError(e.message));
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(''); setMessage('');
    try {
      const payload: any = { phoneNumber };
      if (password) payload.password = password;
      const res = await api.therapist.updateProfile(payload);
      setProfile(res.data);
      setPassword('');
      setMessage('Profile updated');
    } catch (e: any) { setError(e.message); }
  };

  return (
    <div className="flex">
      <TherapistSidebar />
      <main className="flex-1 bg-cream p-6 sm:p-10">
        <h1 className="mb-8 font-display text-3xl font-semibold text-espresso">{t("My Profile")}</h1>

        {profile && (
          <div className="mb-6 max-w-2xl rounded-3xl border border-line bg-ivory p-6 shadow-sm">
            <div className="grid gap-3 text-sm sm:grid-cols-2">
              <div><span className="text-ink-soft">{t("Name:")}</span> <span className="font-medium text-espresso">{profile.name}</span></div>
              <div><span className="text-ink-soft">{t("Gender:")}</span> <span className="font-medium text-espresso">{t(profile.gender)}</span></div>
              <div><span className="text-ink-soft">{t("Username:")}</span> <span className="font-medium text-espresso">{profile.username}</span></div>
              <div><span className="text-ink-soft">{t("Status:")}</span> <span className="font-medium text-espresso">{t(profile.status)}</span></div>
            </div>
          </div>
        )}

        {error && <div role="alert" className="mb-4 max-w-md rounded-2xl border border-booked/30 bg-booked-soft p-3 text-sm text-booked-deep">{t(error)}</div>}
        {message && <div role="status" className="mb-4 max-w-md rounded-2xl border border-free/30 bg-free-soft p-3 text-sm text-free">{t(message)}</div>}

        <form onSubmit={handleSave} className="max-w-md space-y-5 rounded-3xl border border-line bg-ivory p-6 shadow-sm">
          <div>
            <label htmlFor="therapist-phone" className="mb-1.5 block text-sm font-medium text-espresso">{t("Phone Number")}</label>
            <input id="therapist-phone" value={phoneNumber} onChange={e => setPhoneNumber(e.target.value)} className={inputClass} />
          </div>
          <div>
            <label htmlFor="therapist-password" className="mb-1.5 block text-sm font-medium text-espresso">{t("New Password (leave blank to keep)")}</label>
            <input id="therapist-password" type="password" value={password} onChange={e => setPassword(e.target.value)} className={inputClass} />
          </div>
          <button type="submit" className="w-full rounded-full bg-bronze py-3 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep">{t("Save")}</button>
        </form>
      </main>
    </div>
  );
}

export default function Page() {
  return (
    <RequireAuth allowedRoles={['therapist']}>
      <TherapistProfile />
    </RequireAuth>
  );
}
