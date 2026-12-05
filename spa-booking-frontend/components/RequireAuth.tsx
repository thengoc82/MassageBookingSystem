'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ShieldAlert } from 'lucide-react';
import { isExpiredJwt } from '@/lib/api';

interface UserInfo {
  id: number;
  username: string;
  role: string;
  type: string;
}

export default function RequireAuth({ allowedRoles, children }: { allowedRoles: string[]; children: React.ReactNode }) {
  const { t } = useLocale();
  const router = useRouter();
  const [user, setUser] = useState<UserInfo | null>(null);
  const [checked, setChecked] = useState(false);
  const [forbidden, setForbidden] = useState(false);

  useEffect(() => {
    const raw = localStorage.getItem('user');
    const token = localStorage.getItem('access_token');
    const expired = token ? isExpiredJwt(token) : false;

    if (!token || !raw || expired) {
      if (expired) {
        localStorage.removeItem('access_token');
        localStorage.removeItem('user');
      }
      router.replace('/login');
      return;
    }

    try {
      const parsed: UserInfo = JSON.parse(raw);
      if (!allowedRoles.includes(parsed.role)) {
        setForbidden(true);
        setChecked(true);
        return;
      }
      setUser(parsed);
      setChecked(true);
    } catch {
      router.replace('/login');
    }
  }, [allowedRoles, router]);

  if (!checked) {
    return <div className="flex min-h-screen items-center justify-center bg-cream text-ink-soft">{t("Loading...")}</div>;
  }

  if (forbidden) {
    return (
      <div className="flex min-h-[80vh] flex-col items-center justify-center bg-cream px-4">
        <ShieldAlert className="mb-4 h-14 w-14 text-booked" strokeWidth={1.5} aria-hidden="true" />
        <h1 className="font-display text-3xl font-semibold text-espresso">{t("403 Forbidden")}</h1>
        <p className="mt-2 text-ink-soft">{t("You do not have permission to access this page.")}</p>
        <button
          onClick={() => router.push(user?.role === 'admin' ? '/admin' : '/therapist')}
          className="mt-6 rounded-full bg-bronze px-7 py-3 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep"
        >
          {t("Back to my dashboard")}</button>
      </div>
    );
  }

  return <>{children}</>;
}
