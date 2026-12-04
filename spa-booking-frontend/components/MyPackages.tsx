'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import PackageCard from '@/components/PackageCard';
import type { MembershipPackage } from '@/types';

/** The verified customer's packages, with a way to buy another one. */
export default function MyPackages({ phone }: { phone: string }) {
  const { t } = useLocale();
  const [packages, setPackages] = useState<MembershipPackage[]>([]);

  const load = useCallback(async () => {
    try { setPackages((await api.packages.list(phone)).data || []); }
    catch { setPackages([]); }
  }, [phone]);

  // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch; load() sets state after the await
  useEffect(() => { void load(); }, [load]);

  return (
    <section aria-label={t('My packages')} className="mb-8 space-y-4" data-testid="my-packages">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-display text-2xl font-semibold text-espresso">{t('My packages')}</h2>
        <Link href="/packages" className="rounded-full border border-bronze px-5 py-2 text-sm font-semibold text-bronze-deep hover:bg-bronze-soft">{t('Buy a package')}</Link>
      </div>
      {packages.length === 0
        ? <p className="rounded-3xl border border-line bg-ivory p-6 text-ink-soft">{t('You have no packages yet.')}</p>
        : packages.map(pkg => <PackageCard key={pkg.packageId} pkg={pkg} onChanged={() => void load()} />)}
    </section>
  );
}
