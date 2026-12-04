import { expect, test } from '@playwright/test';

const catalog = [
  ...Array.from({ length: 4 }, (_, index) => ({
    type: 'service', courseId: index + 1, courseName: `Main service ${index + 1}`,
    courseType: 'main', duration: 60, price: 300000 + index * 10000,
    label: `60 min · ${300000 + index * 10000}đ`,
    description: 'A concise description of the treatment and its benefits.',
    fullDescription: 'A concise description of the treatment and its benefits. More details are available on demand.',
  })),
  ...Array.from({ length: 3 }, (_, index) => ({
    type: 'addon', courseId: index + 10, courseName: `Add-on ${index + 1}`,
    courseType: 'addon', duration: 15, price: 100000 + index * 10000,
    label: `15 min · ${100000 + index * 10000}đ`, action: 'add', disabled: true,
    description: 'A short supplementary treatment description.',
  })),
];

for (const viewport of [{ width: 390, height: 844 }, { width: 1280, height: 800 }]) {
  test(`service catalog stays compact at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.addInitScript(() => localStorage.setItem('massage-booking-language', 'en'));
    await page.route('**/chat', async route => {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
        success: true, session_id: 'compact-layout', message: 'Choose a service.', choices: catalog,
      }) });
    });
    await page.goto(process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:3000');
    await page.getByRole('button', { name: 'Open chat' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.locator('textarea').fill('Book a massage');
    await dialog.locator('textarea').press('Enter');
    const primary = dialog.getByRole('region', { name: 'Primary service' });
    const addons = dialog.getByRole('region', { name: 'Additional services (Add-ons)' });
    await expect(primary.locator(':scope > div')).toHaveCount(4);
    await expect(addons.locator(':scope > div')).toHaveCount(3);
    await expect(addons.getByRole('button', { name: /Add Add-on 1/ })).toBeDisabled();
    const cards = [...await primary.locator(':scope > div').all(), ...await addons.locator(':scope > div').all()];
    for (const card of cards) {
      const box = await card.boundingBox();
      expect(box?.height).toBeLessThan(105);
    }
    const dialogBox = await dialog.boundingBox();
    expect(dialogBox!.x).toBeGreaterThanOrEqual(0);
    expect(dialogBox!.x + dialogBox!.width).toBeLessThanOrEqual(viewport.width);
    expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await primary.getByText('Details').first().click();
    await expect(primary.locator('details').first()).toHaveAttribute('open', '');
    await expect(primary.locator('details').first()).toContainText('More details are available on demand.');
    expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  });
}
