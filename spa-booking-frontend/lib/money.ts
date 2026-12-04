/** Whole-VND amounts, grouped for the active language, e.g. "1.250.000 VND". */
export function formatVnd(amount: number, locale: 'vi' | 'en'): string {
  return `${amount.toLocaleString(locale === 'vi' ? 'vi-VN' : 'en-US')} VND`;
}
