'use client';

import { useEffect, useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { Clock, MapPin, Phone } from '@/components/icons';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import type { Shop } from '@/types';

const FALLBACK_IMAGE = '/images/ambience-candles.jpg';

/** Compact branch picker used on the home page; the full catalog lives on /shops. */
export default function BranchCards() {
  const { t } = useLocale();
  const [shops, setShops] = useState<Shop[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    api.shops.getAll()
      .then((res: { data?: Shop[] } | Shop[]) => setShops(Array.isArray(res) ? res : res.data || []))
      .catch(() => setError(true));
  }, []);

  if (error) {
    return <p role="alert" className="text-center text-sm text-booked-deep">{t('Could not load the branches. Please try again later.')}</p>;
  }

  if (!shops) {
    return (
      <div className="grid gap-6 md:grid-cols-2" aria-busy="true">
        {[0, 1].map(i => <div key={i} className="h-96 animate-pulse rounded-3xl bg-bronze-soft" />)}
      </div>
    );
  }

  if (shops.length === 0) {
    return <p className="text-center text-sm text-ink-soft">{t('No branches available')}</p>;
  }

  return (
    <div className="grid gap-6 md:grid-cols-2">
      {shops.map(shop => (
        <article key={shop.shopId} className="group flex flex-col overflow-hidden rounded-3xl border border-line bg-ivory shadow-sm transition-shadow hover:shadow-lg">
          <div className="relative h-56 overflow-hidden bg-bronze-soft sm:h-64">
            <Image
              src={shop.imageUrl || FALLBACK_IMAGE}
              alt={shop.shopName}
              fill
              sizes="(min-width: 768px) 50vw, 100vw"
              className="object-cover transition-transform duration-500 group-hover:scale-105"
            />
          </div>
          <div className="flex flex-1 flex-col gap-4 p-6">
            <div>
              <h3 className="text-2xl font-semibold text-espresso">{shop.shopName}</h3>
              {shop.description && <p className="mt-2 text-sm leading-relaxed text-ink-soft">{shop.description}</p>}
            </div>
            <ul className="space-y-2 text-sm text-ink-soft">
              <li className="flex items-start gap-2"><MapPin className="mt-0.5 h-4 w-4 shrink-0 text-bronze" aria-hidden="true" />{shop.address}</li>
              <li className="flex items-center gap-2"><Clock className="h-4 w-4 shrink-0 text-bronze" aria-hidden="true" />{shop.openTime} - {shop.closeTime}</li>
              <li className="flex items-center gap-2"><Phone className="h-4 w-4 shrink-0 text-bronze" aria-hidden="true" />{shop.phoneNumber}</li>
            </ul>
            <Link
              href={`/dashboard?shopId=${shop.shopId}`}
              className="mt-auto inline-flex items-center justify-center rounded-full bg-bronze px-6 py-3 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep"
            >
              {t('Choose a time')}
            </Link>
          </div>
        </article>
      ))}
    </div>
  );
}
