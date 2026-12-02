import { normalizePhone, validateBookingDate, validateBookingTime, validateName, validatePhone, busyMessageKey } from './validation';
import { localDateStr } from './dates';

test('normalizes Vietnamese phone formats to the local form', () => {
  expect(normalizePhone('+84 901 234 567')).toBe('0901234567');
  expect(normalizePhone('84901234567')).toBe('0901234567');
  expect(normalizePhone('090-123-4567')).toBe('0901234567');
});

test('phone must be 10-11 digits starting with 0', () => {
  expect(validatePhone('0901234567')).toBeNull();
  expect(validatePhone('+84901234567')).toBeNull();
  expect(validatePhone('')?.key).toBe('Enter a phone number.');
  expect(validatePhone('09012abc')?.key).toBe('The phone number can only contain digits.');
  expect(validatePhone('12345')?.key).toContain('10-11 digits');
});

test('name rules only apply to a non-empty name', () => {
  expect(validateName('')).toBeNull();
  expect(validateName('A')?.key).toBe('The name is too short.');
  expect(validateName('Anna 2')?.key).toBe('The name cannot contain digits.');
  expect(validateName('Nguyễn Văn An')).toBeNull();
});

test('booking date cannot be past or too far ahead', () => {
  const day = (offset: number) => { const d = new Date(); d.setDate(d.getDate() + offset); return localDateStr(d); };
  expect(validateBookingDate(day(1))).toBeNull();
  expect(validateBookingDate(day(-1))?.key).toBe('You cannot book a date in the past.');
  expect(validateBookingDate(day(200))?.values).toEqual({ days: 90 });
  expect(validateBookingDate('soon')?.key).toBe('The booking date is not valid.');
});

test('booking time must fit branch hours and not be in the past', () => {
  const tomorrow = (() => { const d = new Date(); d.setDate(d.getDate() + 1); return localDateStr(d); })();
  expect(validateBookingTime(tomorrow, '10:00', 60, '09:00', '21:00')).toBeNull();
  expect(validateBookingTime(tomorrow, '08:00', 60, '09:00', '21:00')?.key).toBe('The branch opens at {time}.');
  expect(validateBookingTime(tomorrow, '20:30', 60, '09:00', '21:00')?.key).toBe('The session must end before {time}.');
  expect(validateBookingTime(tomorrow, '25:00', 60)?.key).toBe('The booking time is not valid.');
  expect(validateBookingTime('2000-01-01', '10:00', 60)).toBeNull();
});

test('maps busy backend codes to a message key', () => {
  expect(busyMessageKey('NO_BED_AVAILABLE')).toContain('No beds');
  expect(busyMessageKey('SOMETHING_ELSE')).toBeNull();
});
