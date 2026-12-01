'use client';

import Image from 'next/image';
import Link from 'next/link';
import { BedDouble, CalendarCheck, UserRound } from '@/components/icons';
import { useLocale } from '@/contexts/LocaleContext';
import BranchCards from '@/components/BranchCards';
import NeedPicker from '@/components/NeedPicker';

const SERVICES = [
  { name: 'Full Body Massage', blurb: 'Whole-body massage from 15 to 60 minutes, with the pressure you prefer.', image: '/images/treatment-body.jpg' },
  { name: 'Dry Head Spa', blurb: 'Scalp relaxation that relieves stress and helps you sleep better.', image: '/images/treatment-facial-mask.jpg' },
  { name: 'Aromatherapy', blurb: 'Warm essential oils and candlelight for a deeply relaxing session.', image: '/images/treatment-oil.jpg' },
  { name: 'Foot Reflexology', blurb: 'Pressure-point work on the feet, easy to add to any course.', image: '/images/treatment-hands.jpg' },
];

const STEPS = [
  { icon: BedDouble, title: 'Choose a branch', text: 'Each branch has its own therapists and beds.' },
  { icon: CalendarCheck, title: 'Pick a free time', text: 'Green means free, red means already booked.' },
  { icon: UserRound, title: 'Confirm', text: 'Enter your phone number and get your booking code right away.' },
];

const FAQ = [
  { q: 'What does red on the schedule mean?', a: 'A red block is a time the therapist is already booked. Orange means a therapist is free but every bed at the branch is taken. Green means free to book.' },
  { q: 'Can I choose my therapist?', a: 'Yes. When you come alone, click a free cell of the therapist you like. Groups of 2-3 are assigned therapists and beds automatically.' },
  { q: 'What if someone books my chosen time first?', a: 'You will be told the time is now busy and offered the nearest free times so you can pick again straight away.' },
  { q: 'Can the AI assistant book for me?', a: 'Yes. Open the chat bubble, tell it the date and time you want, and it checks the real schedule and suggests free times.' },
];

export default function Home() {
  const { t } = useLocale();

  return (
    <main>
      <section className="relative overflow-hidden bg-espresso text-white">
        <div className="container mx-auto grid items-center gap-10 px-4 py-14 sm:py-20 lg:grid-cols-[1.1fr_0.9fr]">
          <div>
            <p className="text-sm font-medium uppercase tracking-[0.25em] text-amber">Relax · Recharge · Restore</p>
            <h1 className="mt-4 text-4xl font-semibold leading-tight sm:text-5xl lg:text-6xl">{t('Complete relaxation, booked in a minute')}</h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-white/75">
              {t('See the real free times for each therapist and bed, choose the person you want, and skip the back-and-forth messages.')}
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/shops" className="inline-flex items-center rounded-full bg-amber px-7 py-3.5 text-sm font-semibold text-espresso transition-colors hover:bg-[#E5B358]">
                {t('Book now')}
              </Link>
              <a href="#services" className="inline-flex items-center rounded-full border border-white/30 px-7 py-3.5 text-sm font-semibold text-white transition-colors hover:border-white/70">
                {t('View services')}
              </a>
            </div>
            <ul className="mt-10 flex flex-wrap gap-x-8 gap-y-3 text-sm text-white/70">
              <li>{t('Transparent prices')}</li>
              <li>{t('Choose your therapist and bed')}</li>
              <li>{t('Live availability')}</li>
            </ul>
          </div>
          <div className="relative mx-auto aspect-[4/5] w-full max-w-md overflow-hidden rounded-[2rem] border border-white/10 shadow-2xl lg:max-w-none">
            <Image src="/images/hero.jpg" alt={t('A therapist massaging a guest’s shoulders in a candlelit room')} fill preload sizes="(min-width: 1024px) 40vw, 90vw" className="object-cover" />
          </div>
        </div>
      </section>

      <section className="bg-cream py-16">
        <div className="container mx-auto px-4">
          <NeedPicker />
        </div>
      </section>

      <section id="services" className="scroll-mt-16 bg-ivory py-16">
        <div className="container mx-auto px-4">
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="text-3xl font-semibold text-espresso sm:text-4xl">{t('Our courses')}</h2>
            <p className="mt-3 text-ink-soft">{t('Choose a main course and add extras if you like. The total duration fills your booked time exactly.')}</p>
          </div>
          <div className="mt-10 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
            {SERVICES.map(service => (
              <article key={service.name} className="group overflow-hidden rounded-3xl border border-line bg-cream">
                <div className="relative aspect-[4/5] overflow-hidden">
                  <Image src={service.image} alt="" fill sizes="(min-width: 1024px) 25vw, (min-width: 640px) 50vw, 100vw" className="object-cover transition-transform duration-500 group-hover:scale-105" />
                </div>
                <div className="p-5">
                  <h3 className="text-xl font-semibold text-espresso">{service.name}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-ink-soft">{t(service.blurb)}</p>
                </div>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section className="bg-cream py-16">
        <div className="container mx-auto px-4">
          <h2 className="text-center text-3xl font-semibold text-espresso sm:text-4xl">{t('Book in 3 steps')}</h2>
          <ol className="mx-auto mt-10 grid max-w-4xl gap-6 md:grid-cols-3">
            {STEPS.map((step, index) => (
              <li key={step.title} className="rounded-3xl border border-line bg-ivory p-6 text-center">
                <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-bronze-soft text-bronze-deep">
                  <step.icon className="h-6 w-6" aria-hidden="true" />
                </span>
                <p className="mt-4 text-xs font-medium uppercase tracking-[0.2em] text-bronze">{t('Step {number}', { number: index + 1 })}</p>
                <h3 className="mt-1 text-xl font-semibold text-espresso">{t(step.title)}</h3>
                <p className="mt-2 text-sm text-ink-soft">{t(step.text)}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="bg-ivory py-16">
        <div className="container mx-auto px-4">
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="text-3xl font-semibold text-espresso sm:text-4xl">{t('Our branches')}</h2>
            <p className="mt-3 text-ink-soft">{t('Pick the most convenient branch to see its free times.')}</p>
          </div>
          <div className="mt-10">
            <BranchCards />
          </div>
        </div>
      </section>

      <section className="relative overflow-hidden bg-espresso">
        <div className="container mx-auto grid items-center gap-8 px-4 py-14 md:grid-cols-[0.8fr_1.2fr]">
          <div className="relative mx-auto aspect-[2/3] w-full max-w-xs overflow-hidden rounded-3xl">
            <Image src="/images/cta-poster.jpg" alt={t('Towels, hot stones, oil and a candle on a massage bed')} fill sizes="(min-width: 768px) 25vw, 70vw" className="object-cover" />
          </div>
          <div className="text-white">
            <h2 className="text-3xl font-semibold sm:text-4xl">{t('Ready for an hour just for you?')}</h2>
            <p className="mt-4 max-w-lg text-white/75">{t('Choose a branch, pick a green time, and get your booking code as soon as you confirm.')}</p>
            <Link href="/shops" className="mt-7 inline-flex rounded-full bg-amber px-7 py-3.5 text-sm font-semibold text-espresso transition-colors hover:bg-[#E5B358]">
              {t('Choose a branch and book')}
            </Link>
          </div>
        </div>
      </section>

      <section className="bg-cream py-16">
        <div className="container mx-auto max-w-3xl px-4">
          <h2 className="text-center text-3xl font-semibold text-espresso sm:text-4xl">{t('Frequently asked questions')}</h2>
          <div className="mt-8 space-y-3">
            {FAQ.map(item => (
              <details key={item.q} className="group rounded-2xl border border-line bg-ivory px-5 py-4 open:shadow-sm">
                <summary className="cursor-pointer list-none text-base font-semibold text-espresso marker:content-none">
                  <span className="flex items-center justify-between gap-4">
                    {t(item.q)}
                    <span aria-hidden="true" className="text-bronze transition-transform group-open:rotate-45">+</span>
                  </span>
                </summary>
                <p className="mt-3 text-sm leading-relaxed text-ink-soft">{t(item.a)}</p>
              </details>
            ))}
          </div>
        </div>
      </section>
    </main>
  );
}
