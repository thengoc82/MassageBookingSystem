import { expect, test } from '@playwright/test';
import { execFileSync } from 'node:child_process';

const base = process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:3000';
const api = process.env.TASK_CHOICES_API_URL || 'http://127.0.0.1:5001/api';
const bookingCount = () => process.env.TASK_CHOICES_DB_PATH
  ? Number(execFileSync('sqlite3', [process.env.TASK_CHOICES_DB_PATH, 'select count(*) from bookings'], { encoding: 'utf8' }).trim())
  : undefined;

test.describe('live interactive chatbot choices', () => {
  test.skip(process.env.TASK_CHOICES_LIVE !== '1', 'Requires local Flask, Redis, and chatbot services');
  test.setTimeout(45_000);

  const connectLiveChat = async (page: import('@playwright/test').Page, request: import('@playwright/test').APIRequestContext) => {
    await page.route('**/chat', async (route) => {
      if (route.request().method() === 'OPTIONS') {
        await route.fulfill({ status: 204, headers: {
          'access-control-allow-origin': '*', 'access-control-allow-methods': 'POST, OPTIONS',
          'access-control-allow-headers': 'content-type',
        } });
        return;
      }
      const response = await request.post('http://127.0.0.1:8001/chat', { data: route.request().postDataJSON() });
      await route.fulfill({ status: response.status(), body: await response.body(), headers: {
        'content-type': 'application/json', 'access-control-allow-origin': '*',
      } });
    });
  };

  for (const locale of ['vi', 'en'] as const) {
    test(`${locale} booking mixes typed replies and clicks, then confirms once`, async ({ page, request }) => {
      const before = bookingCount();
      const start = Date.now();
      let selected: { date: string; startTime: string } | undefined;
      for (let offset = 1; offset <= 14 && !selected; offset++) {
        const date = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit' })
          .format(new Date(start + offset * 86_400_000));
        const response = await request.get(`${api}/shops/1/available-slots`, {
          params: { date, duration: '30', numberOfPeople: '2', courseIds: '1' },
        });
        const body = await response.json();
        const first = body.data?.find((slot: { startTime: string; availableCapacity: number }) => slot.availableCapacity >= 2);
        if (first) selected = { date, startTime: first.startTime };
      }
      expect(selected, 'A 2-guest Flask slot is required in the disposable fixture').toBeDefined();
      const slot = selected!;

      await connectLiveChat(page, request);
      await page.addInitScript((language) => localStorage.setItem('massage-booking-language', language), locale);
      await page.goto(base);
      await page.getByRole('button', { name: /Open chat|Mở trò chuyện/ }).click();
      const dialog = page.getByRole('dialog');
      const input = dialog.locator('textarea');
      const send = async (message: string) => { await input.fill(message); await input.press('Enter'); };

      await send(locale === 'vi' ? 'Tôi muốn đặt lịch massage' : 'I want to book a massage');
      await dialog.getByRole('button', { name: /An Nhiên - Bến Thành/ }).click();
      await dialog.getByRole('button', { name: /Massage toàn thân, 30 min/ }).click();
      await send(slot.date);
      await dialog.getByRole('button', { name: locale === 'vi' ? '2 khách' : '2 guests' }).click();
      await dialog.getByRole('button', { name: slot.startTime, exact: true }).click();
      await send(locale === 'vi' ? '0901234567' : '0901234568');
      await expect(dialog.getByLabel(locale === 'vi' ? 'Tiến trình đặt lịch' : 'Booking progress')).toContainText(/600[.,]000/);
      await dialog.getByRole('button', { name: locale === 'vi' ? 'Xác nhận đặt lịch' : 'Confirm booking' }).click();
      await expect(dialog.getByRole('log')).toContainText(/BK\d{12}/);
      await expect(dialog.getByRole('button', { name: locale === 'vi' ? 'Xác nhận đặt lịch' : 'Confirm booking' })).toHaveCount(0);
      if (before !== undefined) expect(bookingCount()).toBe(before + 1);
      await page.unrouteAll({ behavior: 'wait' });
    });
  }

  test('information-only branch click stays outside booking', async ({ page, request }) => {
    const before = bookingCount();
    await connectLiveChat(page, request);
    await page.addInitScript(() => localStorage.setItem('massage-booking-language', 'en'));
    await page.goto(base);
    await page.getByRole('button', { name: 'Open chat' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.locator('textarea').fill('What are the opening hours?');
    await dialog.locator('textarea').press('Enter');
    await dialog.getByRole('button', { name: /An Nhiên - Bến Thành/ }).click();
    await expect(dialog.getByRole('log')).toContainText(/An Nhiên - Bến Thành: open 09:00/);
    await expect(dialog.getByLabel('Booking progress')).toHaveCount(0);
    if (before !== undefined) expect(bookingCount()).toBe(before);
    await page.unrouteAll({ behavior: 'wait' });
  });
});
