'use client';

import { useMemo } from 'react';
import { useLocale } from '@/contexts/LocaleContext';

type Props = {
  payload: string;
  transactionRef: string;
  bookingCode: string;
  amount: number;
  currency?: string;
};

const SIZE = 21;

function isFinderCell(row: number, col: number): boolean {
  const inTopLeft = row < 7 && col < 7;
  const inTopRight = row < 7 && col >= SIZE - 7;
  const inBottomLeft = row >= SIZE - 7 && col < 7;
  return inTopLeft || inTopRight || inBottomLeft;
}

function finderValue(row: number, col: number): boolean {
  const localRow = row >= SIZE - 7 ? row - (SIZE - 7) : row;
  const localCol = col >= SIZE - 7 ? col - (SIZE - 7) : col;
  if (localRow === 0 || localRow === 6 || localCol === 0 || localCol === 6) return true;
  if (localRow >= 2 && localRow <= 4 && localCol >= 2 && localCol <= 4) return true;
  return false;
}

function buildMatrix(payload: string): boolean[][] {
  let hash = 2166136261;
  for (let i = 0; i < payload.length; i += 1) {
    hash ^= payload.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  const matrix: boolean[][] = [];
  for (let row = 0; row < SIZE; row += 1) {
    const line: boolean[] = [];
    for (let col = 0; col < SIZE; col += 1) {
      if (isFinderCell(row, col)) {
        line.push(finderValue(row, col));
      } else if (row === 6 || col === 6) {
        line.push((row + col) % 2 === 0);
      } else {
        const idx = (row * SIZE + col) % Math.max(1, payload.length);
        const code = payload.charCodeAt(idx) ^ (hash >>> ((row + col) % 24));
        line.push(((code + row * 7 + col * 13) & 1) === 1);
      }
    }
    matrix.push(line);
  }
  return matrix;
}

export default function SimulatedQrCode({ payload, transactionRef, bookingCode, amount, currency = 'VND' }: Props) {
  const { locale, t } = useLocale();
  const matrix = useMemo(() => buildMatrix(payload), [payload]);
  const formattedAmount = `${amount.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US')} ${currency}`;

  return (
    <div className="rounded-2xl border border-bronze/40 bg-ivory p-5 text-center shadow-sm">
      <div className="mb-3 rounded-lg bg-nobed-soft px-3 py-1.5 text-xs font-bold uppercase tracking-wider text-espresso">
        SIMULATED PAYMENT - NOT A REAL TRANSACTION
      </div>
      <div className="mx-auto inline-block rounded-xl border border-line bg-white p-3">
        <svg
          role="img"
          aria-label={t('Simulated payment QR code for {code}', { code: bookingCode })}
          width={168}
          height={168}
          viewBox={`0 0 ${SIZE} ${SIZE}`}
          className="block"
        >
          <rect width={SIZE} height={SIZE} fill="#FFFFFF" />
          {matrix.map((row, r) =>
            row.map((filled, c) =>
              filled ? <rect key={`${r}-${c}`} x={c} y={r} width={1} height={1} fill="#2B1E16" /> : null
            )
          )}
        </svg>
      </div>
      <p className="mt-3 text-lg font-bold text-espresso">{formattedAmount}</p>
      <p className="mt-1 text-xs text-ink-soft">
        {t('Booking reference')}: <span className="font-semibold text-espresso">{bookingCode}</span>
      </p>
      <p className="mt-0.5 text-xs text-ink-soft">
        {t('Payment reference')}: <span className="font-mono font-semibold text-espresso">{transactionRef}</span>
      </p>
      <p className="mt-2 text-[11px] text-ink-soft">
        {t('Demonstration QR artifact only. Scanning this code does not transfer real money.')}
      </p>
    </div>
  );
}
