'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { api } from '@/lib/api';
import { useLocale } from '@/contexts/LocaleContext';
import type { Course } from '@/types';

type Profile = { therapistId: number; shopId: number; name: string; gender: string;
  experienceYears: number | null; specialties: string | null; courseIds: number[] };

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
  return <main className="mx-auto max-w-xl p-8 text-basalt">
    {error && <p role="alert">{t(error)}</p>}
    {!profile && !error && <p>{t('Loading therapist profile...')}</p>}
    {profile && <><h1 className="text-3xl font-bold">{profile.name}</h1>
      <p className="mt-3">{t(profile.gender)}</p>
      {profile.experienceYears != null && <p>{profile.experienceYears} {t('years of experience')}</p>}
      {profile.specialties && <p>{profile.specialties}</p>}
      <h2 className="mt-6 font-semibold">{t('Qualified courses')}</h2>
      <ul className="mt-2 list-disc pl-5">{courses.filter(course => profile.courseIds.includes(course.courseId)).map(course => <li key={course.courseId}>{course.courseName}</li>)}</ul>
      <Link className="mt-6 inline-block rounded-lg bg-basalt px-5 py-3 text-white" href={`/dashboard?shopId=${profile.shopId}&therapistId=${profile.therapistId}`}>{t('Book with this therapist')}</Link>
    </>}
  </main>;
}
