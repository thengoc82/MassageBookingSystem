'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useEffect } from 'react';
import Image from 'next/image';
import { Clock, MapPin, Phone } from '@/components/icons';
import { api } from '@/lib/api';
import { bookableCourses, bookableOptions } from '@/lib/course-options';
import type { Course, Shop } from '@/types';

const FALLBACK_IMAGE = '/images/ambience-candles.jpg';

export default function ShopsPage() {
  const { locale, t } = useLocale();
  const [shops, setShops] = useState<Shop[]>([]);
  const [coursesByShop, setCoursesByShop] = useState<Record<number, Course[]>>({});
  const [courseErrors, setCourseErrors] = useState<number[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadShops();
  }, []);

  const loadShops = async () => {
    try {
      const response = await api.shops.getAll();
      if (response.success) {
        const openShops = response.data as Shop[];
        setShops(openShops);
        const results = await Promise.allSettled(openShops.map(shop => api.shops.getCourses(shop.shopId)));
        const catalog: Record<number, Course[]> = {};
        const errors: number[] = [];
        results.forEach((result, index) => {
          const id = openShops[index].shopId;
          if (result.status === 'fulfilled') catalog[id] = bookableCourses(result.value.data || result.value);
          else errors.push(id);
        });
        setCoursesByShop(catalog);
        setCourseErrors(errors);
      }
    } catch (error) {
      console.error('Failed to load shops:', error);
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-cream py-12">
        <div className="container mx-auto px-4">
          <div className="text-center text-ink-soft">{t("Loading shops...")}</div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-cream py-12 sm:py-16">
      <div className="container mx-auto px-4">
        <div className="mx-auto mb-10 max-w-2xl text-center">
          <p className="text-sm font-medium uppercase tracking-[0.2em] text-bronze">{t('Step 1 of 3')}</p>
          <h1 className="mt-3 text-4xl font-semibold text-espresso sm:text-5xl">{t("Our Locations")}</h1>
          <p className="mt-4 text-ink-soft">{t('Each branch has its own therapists and beds. Choose one to see its free times.')}</p>
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          {shops.map((shop) => (
            <article key={shop.shopId} className="group flex flex-col overflow-hidden rounded-3xl border border-line bg-ivory shadow-sm">
              <div className="relative h-56 overflow-hidden bg-bronze-soft sm:h-72">
                <Image
                  src={shop.imageUrl || FALLBACK_IMAGE}
                  alt={shop.shopName}
                  fill
                  sizes="(min-width: 1024px) 50vw, 100vw"
                  className="object-cover transition-transform duration-500 group-hover:scale-105"
                />
                <span className="absolute left-4 top-4 rounded-full bg-espresso/80 px-3 py-1 text-xs font-medium text-white backdrop-blur">
                  {t(shop.status)}
                </span>
              </div>

              <div className="flex flex-1 flex-col gap-5 p-6">
                <div>
                  <h2 className="text-2xl font-semibold text-espresso">{shop.shopName}</h2>
                  {shop.description && <p className="mt-2 text-sm leading-relaxed text-ink-soft">{shop.description}</p>}
                </div>
                <ul className="space-y-2 text-sm text-ink-soft">
                  <li className="flex items-start gap-2"><MapPin className="mt-0.5 h-4 w-4 shrink-0 text-bronze" aria-hidden="true" /><span>{shop.address}</span></li>
                  <li className="flex items-center gap-2"><Phone className="h-4 w-4 shrink-0 text-bronze" aria-hidden="true" /><span>{shop.phoneNumber}</span></li>
                  <li className="flex items-center gap-2"><Clock className="h-4 w-4 shrink-0 text-bronze" aria-hidden="true" /><span>{shop.openTime} - {shop.closeTime}</span></li>
                </ul>

                <div className="border-t border-line pt-4">
                  <h3 className="font-semibold text-espresso">{t("Services and add-ons")}</h3>
                  {courseErrors.includes(shop.shopId) && <p role="alert" className="mt-2 text-sm text-booked-deep">{t("Services could not be loaded.")}</p>}
                  {!courseErrors.includes(shop.shopId) && (coursesByShop[shop.shopId] || []).length === 0 && <p className="mt-2 text-sm text-ink-soft">{t("No bookable services are available.")}</p>}
                  {(['main', 'addon'] as const).map(type => {
                    const entries = (coursesByShop[shop.shopId] || []).filter(course => course.courseType === type);
                    return entries.length ? <div key={type} className="mt-3">
                      <h4 className="text-xs font-medium uppercase tracking-wider text-bronze">{t(type === 'main' ? 'Main courses' : 'Optional add-ons')}</h4>
                      <ul className="mt-2 space-y-1.5 text-sm text-espresso">{entries.map(course => <li key={course.courseId}>
                        <span className="font-medium">{course.courseName}</span>: <span className="text-ink-soft">{bookableOptions(course).map(option => `${option.duration} ${t('min')} · ${option.price.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US')} VND`).join(', ')}</span>
                      </li>)}</ul>
                    </div> : null;
                  })}
                  <p className="mt-3 text-xs text-ink-soft">{t("Time availability is checked after you choose a date and duration.")}</p>
                </div>

                {(coursesByShop[shop.shopId] || []).some(course => course.courseType === 'main') && <a
                  href={`/dashboard?shopId=${shop.shopId}`}
                  className="mt-auto inline-flex items-center justify-center rounded-full bg-bronze px-6 py-3 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep"
                >
                  {t("Choose a time")}</a>}
              </div>
            </article>
          ))}
        </div>
      </div>
    </div>
  );
}
