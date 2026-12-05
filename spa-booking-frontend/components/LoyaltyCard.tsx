'use client';

import { useEffect, useState } from 'react';
import { useLocale } from '@/contexts/LocaleContext';
import { api } from '@/lib/api';
import { formatVnd } from '@/lib/money';
import type { LoyaltySummary } from '@/types';

const HISTORY_LABEL = { earn: 'Points earned', redeem: 'Points redeemed', reverse_earn: 'Points reversed', restore_redeem: 'Points returned' } as const;

/** Rank thresholds mirror the API; the bar only needs spend-to-next, which the API sends. */
export default function LoyaltyCard({ phone }: { phone: string }) {
  const { locale, t } = useLocale();
  const [summary, setSummary] = useState<LoyaltySummary | null>(null);

  useEffect(() => {
    let active = true;
    let latestRequest = 0;
    const refresh = () => {
      // The balance is a ledger projection; fetch it again after checkout in another tab or session.
      const request = ++latestRequest;
      Promise.resolve(api.loyalty.get(phone))
        .then(response => { if (active && request === latestRequest) setSummary(response ? (response.data || response) : null); })
        .catch(() => undefined);
    };
    refresh();
    const onVisible = () => { if (document.visibilityState === 'visible') refresh(); };
    window.addEventListener('focus', refresh);
    window.addEventListener('loyalty:refresh', refresh);
    document.addEventListener('visibilitychange', onVisible);
    const timer = window.setInterval(onVisible, 30_000);
    return () => {
      active = false;
      window.removeEventListener('focus', refresh);
      window.removeEventListener('loyalty:refresh', refresh);
      document.removeEventListener('visibilitychange', onVisible);
      window.clearInterval(timer);
    };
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
          <button type="button" onClick={() => window.dispatchEvent(new Event('loyalty:refresh'))} className="mt-2 text-xs font-semibold text-amber underline underline-offset-4">{t('Refresh points')}</button>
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
        <p className="mt-3 text-sm text-white/80">{t('Points are credited after payment and your massage is completed.')} {t('Package visits do not earn separate points.')}</p>
      </div>
      <details className="mt-5 border-t border-white/20 pt-4">
        <summary className="cursor-pointer text-sm font-semibold">{t('Points history')}</summary>
        <div className="mt-3 space-y-2 text-sm">
          {!summary.recent?.length && <p className="text-white/70">{t('No points activity yet.')}</p>}
          {summary.recent?.map((entry, index) => <div key={`${entry.createdAt}-${index}`} className="flex justify-between gap-4 border-b border-white/10 pb-2">
            <span>{t(HISTORY_LABEL[entry.kind])}{entry.createdAt ? ` · ${new Intl.DateTimeFormat(locale === 'vi' ? 'vi-VN' : 'en-US', { dateStyle: 'medium' }).format(new Date(`${entry.createdAt.replace(/Z$/, '')}Z`))}` : ''}</span>
            <span className="font-semibold tabular-nums">{entry.rewardPoints > 0 ? '+' : ''}{entry.rewardPoints.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US')}</span>
          </div>)}
        </div>
      </details>
    </section>
  );
}
