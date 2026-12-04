import { fireEvent, render, screen } from '@testing-library/react';
import { LocaleProvider } from '@/contexts/LocaleContext';
import FontSizeControl, { FONT_SCALE_KEY } from './FontSizeControl';

function setup() {
  return render(<LocaleProvider><FontSizeControl /></LocaleProvider>);
}

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.style.removeProperty('--font-scale');
});

test('A+ and A- change the root scale and remember the choice', () => {
  setup();
  fireEvent.click(screen.getByRole('button', { name: /increase text size|tăng cỡ chữ/i }));
  expect(document.documentElement.style.getPropertyValue('--font-scale')).toBe('1.25');
  expect(window.localStorage.getItem(FONT_SCALE_KEY)).toBe('2');
  fireEvent.click(screen.getByRole('button', { name: /decrease text size|giảm cỡ chữ/i }));
  fireEvent.click(screen.getByRole('button', { name: /decrease text size|giảm cỡ chữ/i }));
  expect(document.documentElement.style.getPropertyValue('--font-scale')).toBe('1');
  expect(screen.getByRole('button', { name: /decrease text size|giảm cỡ chữ/i })).toBeDisabled();
});

test('restores the saved size on load', () => {
  window.localStorage.setItem(FONT_SCALE_KEY, '3');
  setup();
  expect(screen.getByRole('button', { name: /increase text size|tăng cỡ chữ/i })).toBeDisabled();
});
