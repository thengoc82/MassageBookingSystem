import type { Booking } from '@/types';

/** Cancelling closer than this to the start is a "late cancellation" (the API decides; this only warns). */
export const FREE_CANCEL_HOURS = 2;

export function isLateCancellation(booking: Pick<Booking, 'bookingDate' | 'startTime'>, now = new Date()): boolean {
  const start = new Date(`${booking.bookingDate}T${booking.startTime}:00`);
  if (Number.isNaN(start.getTime())) return false;
  return start.getTime() - now.getTime() < FREE_CANCEL_HOURS * 3600 * 1000;
}

type Translate = (key: string, values?: Record<string, string | number>) => string;

/** The confirmation text shown before cancelling, with the late-cancellation and refund notes that apply. */
export function cancelWarning(booking: Pick<Booking, 'bookingDate' | 'startTime' | 'paymentStatus'> | undefined, t: Translate): string {
  const lines = [t('Are you sure you want to cancel this booking?')];
  if (booking && isLateCancellation(booking)) {
    lines.push(t('Cancelling less than 2 hours before the start counts as a late cancellation. Three late cancellations in 90 days stop you from booking online.'));
  }
  if (booking?.paymentStatus === 'paid') lines.push(t('This booking is paid, so it will be refunded in full.'));
  return lines.join('\n\n');
}
