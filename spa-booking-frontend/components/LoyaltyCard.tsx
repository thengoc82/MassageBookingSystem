'use client';

import { useEffect, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import { formatVnd } from '@/lib/money';
import type { LoyaltySummary } from '@/types';

/** Rank thresholds mirror the API; the bar only needs spend-to-next, which the API sends. */
export default function LoyaltyCard({ phone }: { phone: string }) {
  const { locale, t } = useLocale();
  const [summary, setSummary] = useState<LoyaltySummary | null>(null);

  useEffect(() => {
    let active = true;
    // Membership is a bonus on this page: if it cannot load, the bookings still work.
    Promise.resolve(api.loyalty?.get(phone))
      .then(response => { if (active) setSummary(response ? (response.data || response) : null); })
      .catch(() => { if (active) setSummary(null); });
    return () => { active = false; };
  }, [phone]);

  if (!summary) return null;
  const next = summary.nextRank;
  const total = summary.spendLast12Months + (next?.spendNeeded ?? 0);
  const progress = next && total > 0 ? Math.min(100, Math.round((summary.spendLast12Months / total) * 100)) : 100;

  return (
    <section aria-label={t('Membership')} data-testid="loyalty-card" className="mb-8 rounded-3xl border border-line bg-espresso p-6 text-white shadow-sm sm:p-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-amber">{t('Membership')}</p>
          <p className="mt-1 font-display text-3xl font-semibold" data-testid="loyalty-rank">{t(summary.rank)}</p>
          <p className="mt-1 text-sm text-white/70">
            {t('Discount')} {summary.discountPercent}% · {t('Earn rate ×{rate}', { rate: summary.earnMultiplier })}
          </p>
        </div>
        <div className="text-right">
          <p className="text-xs font-semibold uppercase tracking-wider text-amber">{t('Reward Points')}</p>
          <p className="mt-1 font-display text-3xl font-semibold" data-testid="loyalty-points">{summary.rewardPoints.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US')}</p>
          <p className="mt-1 text-sm text-white/70">{t('Worth {amount}', { amount: formatVnd(summary.rewardPoints * summary.rewardPointValue, locale) })}</p>
        </div>
      </div>

      <div className="mt-5">
        <div className="h-2 overflow-hidden rounded-full bg-white/15" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} aria-label={t('Progress to the next rank')}>
          <div className="h-full rounded-full bg-amber" style={{ width: `${progress}%` }} />
        </div>
        <p className="mt-2 text-sm text-white/80">
          {next
            ? t('{amount} more spending to reach {rank}', { amount: formatVnd(next.spendNeeded, locale), rank: t(next.name) })
            : t('You are at the top rank.')}
          {' · '}{t('Spent in the last 12 months')}: {formatVnd(summary.spendLast12Months, locale)}
        </p>
        {summary.expiringSoonPoints > 0 && <p className="mt-1 text-sm text-amber">{t('{points} points expire within 30 days', { points: summary.expiringSoonPoints })}</p>}
      </div>
    </section>
  );
}
