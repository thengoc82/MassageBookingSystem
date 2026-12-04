import { cancelWarning, isLateCancellation } from './cancellation';
import type { Booking } from '@/types';

const t = (key: string) => key;
const at = (hoursFromNow: number) => {
  const d = new Date(Date.now() + hoursFromNow * 3600 * 1000);
  const pad = (n: number) => String(n).padStart(2, '0');
  return { bookingDate: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`, startTime: `${pad(d.getHours())}:${pad(d.getMinutes())}` };
};

test('flags cancellations closer than two hours', () => {
  expect(isLateCancellation(at(1))).toBe(true);
  expect(isLateCancellation(at(5))).toBe(false);
});

test('warning adds late and refund notes only when they apply', () => {
  const early = cancelWarning({ ...at(24), paymentStatus: 'unpaid' } as Booking, t);
  expect(early).not.toMatch(/late cancellation/);
  const lateAndPaid = cancelWarning({ ...at(1), paymentStatus: 'paid' } as Booking, t);
  expect(lateAndPaid).toMatch(/late cancellation/);
  expect(lateAndPaid).toMatch(/refunded in full/);
});
