'use client';

import { useEffect } from 'react';
import { X } from '@/components/icons';
import { useLocale } from '@/contexts/LocaleContext';
import type { TherapistInfo } from '@/types';

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map(p => p[0]?.toUpperCase())
    .join('');
}

export function splitList(value?: string | null): string[] {
  return (value || '').split(',').map(part => part.trim()).filter(Boolean);
}

export function StaffAvatar({ staff, size = 40 }: { staff: Pick<TherapistInfo, 'name' | 'photoUrl'>; size?: number }) {
  if (staff.photoUrl) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={staff.photoUrl}
        alt=""
        width={size}
        height={size}
        className="shrink-0 rounded-full object-cover object-top"
        style={{ width: size, height: size }}
      />
    );
  }
  return (
    <span
      aria-hidden="true"
      className="flex shrink-0 items-center justify-center rounded-full bg-bronze-soft font-semibold text-bronze-deep"
      style={{ width: size, height: size, fontSize: Math.max(11, size * 0.36) }}
    >
      {initials(staff.name)}
    </span>
  );
}

/** One short line under a staff name: experience and first specialty. */
export function staffSubtitle(staff: TherapistInfo, t: (key: string, values?: Record<string, string | number>) => string): string {
  const parts: string[] = [];
  if (staff.experienceYears != null) parts.push(`${staff.experienceYears} ${t('years of experience')}`);
  const [first] = splitList(staff.specialties);
  if (first) parts.push(first);
  return parts.join(' · ');
}

interface CardProps {
  staff: TherapistInfo;
  onClose?: () => void;
  onChoose?: () => void;
  chooseLabel?: string;
  profileHref?: string;
}

export function StaffCard({ staff, onClose, onChoose, chooseLabel, profileHref }: CardProps) {
  const { t } = useLocale();
  const specialties = splitList(staff.specialties);
  const languages = splitList(staff.languages);

  return (
    <div className="relative w-full max-w-md overflow-hidden rounded-3xl border border-line bg-ivory shadow-xl" style={{ backgroundColor: 'var(--card-bg, #FFFCF7)' }}>
      {onClose && (
        <button type="button" onClick={onClose} aria-label={t('Close')} className="absolute right-3 top-3 z-10 rounded-full bg-ivory/90 p-1.5 text-ink-soft hover:text-espresso">
          <X className="h-5 w-5" aria-hidden="true" />
        </button>
      )}
      <div className="flex items-center gap-4 bg-bronze-soft p-6" style={{ backgroundColor: 'var(--color-bronze-soft, #F4E6D4)' }}>
        <StaffAvatar staff={staff} size={72} />
        <div>
          <h3 className="text-xl font-semibold text-espresso">{staff.name}</h3>
          <p className="text-sm text-ink-soft">
            {t(staff.gender)}
            {staff.experienceYears != null && ` · ${staff.experienceYears} ${t('years of experience')}`}
          </p>
        </div>
      </div>
      <div className="space-y-4 p-6 text-sm">
        {staff.bio && <p className="leading-relaxed text-ink-soft">{staff.bio}</p>}
        {specialties.length > 0 && (
          <div>
            <p className="mb-2 text-xs font-medium uppercase tracking-wider text-bronze">{t('Specialties')}</p>
            <ul className="flex flex-wrap gap-2">
              {specialties.map(s => <li key={s} className="rounded-full border border-line bg-cream px-3 py-1 text-espresso">{s}</li>)}
            </ul>
          </div>
        )}
        {languages.length > 0 && (
          <div>
            <p className="mb-2 text-xs font-medium uppercase tracking-wider text-bronze">{t('Languages')}</p>
            <p className="text-espresso">{languages.join(', ')}</p>
          </div>
        )}
        {profileHref && <a href={profileHref} className="inline-block text-bronze-deep underline underline-offset-4">{t('View profile')}</a>}
        {onChoose && (
          <button type="button" onClick={onChoose} className="w-full rounded-full bg-bronze px-5 py-3 text-sm font-semibold text-white transition-colors hover:bg-bronze-deep">
            {chooseLabel ?? t('Choose this therapist')}
          </button>
        )}
      </div>
    </div>
  );
}

interface DialogProps {
  staff: TherapistInfo | null;
  onClose: () => void;
  onChoose?: () => void;
  chooseLabel?: string;
  profileHref?: string;
}

export function StaffProfileDialog({ staff, onClose, onChoose, chooseLabel, profileHref }: DialogProps) {
  const { t } = useLocale();

  useEffect(() => {
    if (!staff) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [staff, onClose]);

  if (!staff) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t('Therapist profile')}
      className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/60 p-4"
      style={{ backgroundColor: 'rgba(43, 30, 22, 0.6)' }}
      onClick={onClose}
    >
      <div onClick={e => e.stopPropagation()} className="w-full max-w-md">
        <StaffCard staff={staff} onClose={onClose} onChoose={onChoose} chooseLabel={chooseLabel} profileHref={profileHref} />
      </div>
    </div>
  );
}
