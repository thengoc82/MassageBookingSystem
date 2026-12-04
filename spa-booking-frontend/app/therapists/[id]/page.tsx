'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { api } from '@/lib/api';
import { useLocale } from '@/contexts/LocaleContext';
import type { Course } from '@/types';

type Profile = { therapistId: number; shopId: number; name: string; gender: string;
  photoUrl?: string | null; bio?: string | null; languages?: string | null;
  experienceYears: number | null; specialties: string | null; courseIds: number[] };

function splitList(value?: string | null): string[] {
  return (value || '').split(',').map(item => item.trim()).filter(Boolean);
}

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map(part => part[0]?.toUpperCase()).join('');
}

function Chips({ items }: { items: string[] }) {
  return <ul className="mt-2 flex flex-wrap gap-2">{items.map(item =>
    <li key={item} className="rounded-full border border-line bg-cream px-3 py-1 text-sm text-espresso">{item}</li>)}</ul>;
}

export default function TherapistProfilePage() {
  const { t } = useLocale();
  const { id } = useParams<{ id: string }>();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    api.therapists.getProfile(Number(id)).then(async result => {
      const value = (result.data || result) as Profile;
      const catalog = await api.shops.getCourses(value.shopId);
      if (active) { setProfile(value); setCourses(catalog.data || catalog); }
    }).catch(() => { if (active) setError('Could not load this therapist profile.'); });
    return () => { active = false; };
  }, [id]);

  const specialties = splitList(profile?.specialties);
  const languages = splitList(profile?.languages);
  const qualified = profile ? courses.filter(course => profile.courseIds.includes(course.courseId)) : [];

  return <main className="min-h-[calc(100vh-57px)] bg-cream px-4 py-10 text-espresso" style={{ backgroundColor: 'var(--background, #F8F2E9)' }}>
    <div className="mx-auto max-w-2xl">
      {error && <p role="alert" className="rounded-2xl border border-booked/30 bg-booked-soft p-4 text-booked-deep">{t(error)}</p>}
      {!profile && !error && <p className="text-ink-soft">{t('Loading therapist profile...')}</p>}
      {profile && <article className="overflow-hidden rounded-3xl border border-line bg-ivory shadow-sm" style={{ backgroundColor: 'var(--card-bg, #FFFCF7)' }}>
        <div className="flex flex-col items-center gap-5 bg-bronze-soft p-8 text-center sm:flex-row sm:text-left" style={{ backgroundColor: 'var(--color-bronze-soft, #F4E6D4)' }}>
          {profile.photoUrl ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={profile.photoUrl} alt={profile.name} className="h-28 w-28 shrink-0 rounded-full border-4 border-ivory object-cover object-top" />
          ) : (
            <span aria-hidden="true" className="flex h-28 w-28 shrink-0 items-center justify-center rounded-full border-4 border-ivory bg-ivory font-display text-3xl font-semibold text-bronze-deep">{initials(profile.name)}</span>
          )}
          <div>
            <h1 className="font-display text-3xl font-semibold">{profile.name}</h1>
            <p className="mt-1 text-ink-soft">
              {t(profile.gender)}
              {profile.experienceYears != null && <> · {profile.experienceYears} {t('years of experience')}</>}
            </p>
          </div>
        </div>

        <div className="space-y-6 p-8">
          {profile.bio && <section>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-bronze">{t('About')}</h2>
            <p className="mt-2 leading-relaxed text-ink-soft">{profile.bio}</p>
          </section>}
          {specialties.length > 0 && <section>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-bronze">{t('Specialties')}</h2>
            <Chips items={specialties} />
          </section>}
          {languages.length > 0 && <section>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-bronze">{t('Languages')}</h2>
            <Chips items={languages} />
          </section>}
          <section>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-bronze">{t('Qualified courses')}</h2>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-espresso">{qualified.map(course => <li key={course.courseId}>{course.courseName}</li>)}</ul>
          </section>
          <Link className="inline-block rounded-full bg-bronze px-7 py-3 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep" href={`/dashboard?shopId=${profile.shopId}&therapistId=${profile.therapistId}`}>{t('Book with this therapist')}</Link>
        </div>
      </article>}
    </div>
  </main>;
}
