import { localDateStr, timeToMin } from '@/lib/dates';

/** A message key (English text, translated with t()) plus its interpolation values. */
export interface FieldError {
  key: string;
  values?: Record<string, string | number>;
}

export function normalizePhone(raw: string): string {
  let cleaned = raw.replace(/[\s.\-()]/g, '');
  if (cleaned.startsWith('+84')) cleaned = '0' + cleaned.slice(3);
  else if (cleaned.startsWith('84') && (cleaned.length === 11 || cleaned.length === 12)) cleaned = '0' + cleaned.slice(2);
  return cleaned;
}

/** Mirrors the backend rule: a 10-11 digit number starting with 0 (or +84). */
export function validatePhone(raw: string): FieldError | null {
  if (!raw.trim()) return { key: 'Enter a phone number.' };
  if (/[^\d\s.\-()+]/.test(raw)) return { key: 'The phone number can only contain digits.' };
  if (!/^0\d{9,10}$/.test(normalizePhone(raw))) return { key: 'The phone number must have 10-11 digits and start with 0 (or +84).' };
  return null;
}

export function validateName(raw: string): FieldError | null {
  const name = raw.trim();
  if (!name) return null;
  if (name.length < 2) return { key: 'The name is too short.' };
  if (name.length > 60) return { key: 'The name can have at most 60 characters.' };
  if (/\d/.test(name)) return { key: 'The name cannot contain digits.' };
  return null;
}

export function validateBookingDate(date: string | null, maxAdvanceDays = 90): FieldError | null {
  if (!date || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return { key: 'The booking date is not valid.' };
  if (date < localDateStr()) return { key: 'You cannot book a date in the past.' };
  const limit = new Date();
  limit.setDate(limit.getDate() + maxAdvanceDays);
  if (date > localDateStr(limit)) return { key: 'Bookings can be made at most {days} days ahead.', values: { days: maxAdvanceDays } };
  return null;
}

export function validateBookingTime(
  date: string | null,
  time: string | null,
  duration: number,
  openTime?: string,
  closeTime?: string,
): FieldError | null {
  if (!time || !/^([01]?\d|2[0-3]):[0-5]\d$/.test(time)) return { key: 'The booking time is not valid.' };
  const start = timeToMin(time);
  if (openTime && start < timeToMin(openTime)) return { key: 'The branch opens at {time}.', values: { time: openTime } };
  if (closeTime && start + duration > timeToMin(closeTime)) return { key: 'The session must end before {time}.', values: { time: closeTime } };
  if (date === localDateStr()) {
    const now = new Date();
    if (start <= now.getHours() * 60 + now.getMinutes()) return { key: 'This time has already passed. Please choose another time.' };
  }
  return null;
}

/** Backend codes returned when a slot is taken between choosing it and confirming. */
export const BUSY_CODES = ['SLOT_UNAVAILABLE', 'INSUFFICIENT_THERAPISTS', 'NO_BED_AVAILABLE'];

const BUSY_MESSAGE_KEYS: Record<string, string> = {
  SLOT_UNAVAILABLE: 'This time was just booked or the staff member is busy. Please choose another time.',
  INSUFFICIENT_THERAPISTS: 'Not enough staff are free at this time for your group. Please choose another time.',
  NO_BED_AVAILABLE: 'No beds are left at this time. Please choose another time.',
};

export function busyMessageKey(code: string | undefined): string | null {
  return (code && BUSY_MESSAGE_KEYS[code]) || null;
}
