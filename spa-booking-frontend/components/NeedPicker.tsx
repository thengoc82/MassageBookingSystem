'use client';

import { useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { useLocale } from '@/contexts/LocaleContext';

const NEEDS = [
  {
    id: 'neck',
    label: 'Stiff neck and shoulders',
    title: 'Full Body Massage, focused on neck and shoulders',
    blurb: 'Firm pressure to release the neck and shoulders after long hours at a desk. Choose 45-60 minutes to work deeper.',
    image: '/images/treatment-body.jpg',
  },
  {
    id: 'back',
    label: 'Lower back pain',
    title: 'Aromatherapy with a premium mattress',
    blurb: 'Warm oils and a soft mattress help the back muscles let go and make it easier to sleep deeply afterwards.',
    image: '/images/treatment-oil.jpg',
  },
  {
    id: 'legs',
    label: 'Heavy legs',
    title: 'Foot Reflexology',
    blurb: 'Pressure-point work on the soles, ideal after a day on your feet. It can be added to any main course.',
    image: '/images/treatment-hands.jpg',
  },
  {
    id: 'head',
    label: 'Tense head, poor sleep',
    title: 'Dry Head Spa',
    blurb: 'A gentle scalp massage that eases stress and headaches. Thirty minutes is enough to feel the difference.',
    image: '/images/treatment-facial.jpg',
  },
];

export default function NeedPicker() {
  const { t } = useLocale();
  const [active, setActive] = useState(NEEDS[0].id);
  const current = NEEDS.find(need => need.id === active) ?? NEEDS[0];

  return (
    <div className="grid items-stretch gap-8 lg:grid-cols-[1fr_1.1fr]">
      <div>
        <h3 className="text-2xl font-semibold text-espresso">{t('Where do you feel it?')}</h3>
        <p className="mt-2 text-ink-soft">{t('Pick the area that bothers you and we will suggest a course.')}</p>
        <div role="tablist" aria-label={t('Body area')} className="mt-6 flex flex-wrap gap-3">
          {NEEDS.map(need => {
            const selected = need.id === active;
            return (
              <button
                key={need.id}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => setActive(need.id)}
                className={`rounded-full border px-5 py-2.5 text-sm font-medium transition-colors ${
                  selected
                    ? 'border-bronze bg-bronze text-white'
                    : 'border-line bg-ivory text-espresso hover:border-bronze'
                }`}
              >
                {t(need.label)}
              </button>
            );
          })}
        </div>
      </div>

      <div role="tabpanel" className="flex overflow-hidden rounded-3xl border border-line bg-ivory shadow-sm">
        <div className="relative hidden w-2/5 shrink-0 sm:block">
          <Image src={current.image} alt="" fill sizes="25vw" className="object-cover" />
        </div>
        <div className="flex flex-col justify-center gap-3 p-6 sm:p-8">
          <p className="text-xs font-medium uppercase tracking-[0.2em] text-bronze">{t('Suggested for you')}</p>
          <h4 className="font-display text-xl font-semibold text-espresso">{t(current.title)}</h4>
          <p className="text-sm leading-relaxed text-ink-soft">{t(current.blurb)}</p>
          <Link href="/shops" className="mt-2 inline-flex w-fit items-center rounded-full bg-espresso px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-espresso-2">
            {t('Book this course')}
          </Link>
        </div>
      </div>
    </div>
  );
}
