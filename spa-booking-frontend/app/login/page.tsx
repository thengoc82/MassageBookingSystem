'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { login } from '@/lib/api';

const inputClass = 'w-full rounded-xl border border-line bg-white px-4 py-3 text-sm text-espresso placeholder:text-ink-soft/60';

export default function LoginPage() {
  const { t } = useLocale();
  const router = useRouter();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!username || !password) { setError('Username and password required'); return; }

    setLoading(true);
    setError('');

    try {
      const res = await login({ username, password });
      localStorage.setItem('access_token', res.data.access_token);
      localStorage.setItem('user', JSON.stringify(res.data.user));
      router.push(res.data.user.role === 'admin' ? '/admin' : res.data.user.role === 'therapist' ? '/therapist' : '/dashboard');
    } catch (err: any) {
      setError(err.message || 'Login failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-[80vh] items-center justify-center bg-cream px-4 py-12">
      <div className="w-full max-w-md rounded-3xl border border-line bg-ivory p-8 shadow-sm sm:p-10">
        <p className="text-center text-xs font-medium uppercase tracking-[0.25em] text-bronze">{t("Massage Booking App")}</p>
        <h1 className="mb-8 mt-2 text-center font-display text-3xl font-semibold text-espresso">{t("Login")}</h1>

        <form onSubmit={handleSubmit} className="space-y-5">
          <div>
            <label htmlFor="login-username" className="mb-1.5 block text-sm font-medium text-espresso">{t("Username")}</label>
            <input
              id="login-username"
              type="text"
              value={username}
              onChange={e => setUsername(e.target.value)}
              className={inputClass}
              placeholder={t("Enter username")}
            />
          </div>

          <div>
            <label htmlFor="login-password" className="mb-1.5 block text-sm font-medium text-espresso">{t("Password")}</label>
            <input
              id="login-password"
              type="password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              className={inputClass}
              placeholder={t("Enter password")}
            />
          </div>

          {error && (
            <div role="alert" className="rounded-xl border border-booked/30 bg-booked-soft p-3 text-sm text-booked-deep">{t(error)}</div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-full bg-bronze py-3 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep disabled:bg-off disabled:text-ink-soft"
          >
            {t(loading ? 'Logging in...' : 'Login')}
          </button>
        </form>
      </div>
    </div>
  );
}
