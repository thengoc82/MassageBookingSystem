import { expect, test } from '@playwright/test';

const catalog = [
  ...Array.from({ length: 4 }, (_, index) => ({
    type: 'service', courseId: index + 1, courseName: `Main service ${index + 1}`,
    courseType: 'main', duration: 60, price: 300000 + index * 10000,
    label: `60 min · ${300000 + index * 10000}đ`,
    description: 'A concise description of the treatment and its benefits.',
    fullDescription: 'A concise description of the treatment and its benefits. More details are available on demand across several lines on a narrow screen.',
  })),
  ...Array.from({ length: 3 }, (_, index) => ({
    type: 'addon', courseId: index + 10, courseName: `Add-on ${index + 1}`,
    courseType: 'addon', duration: 15, price: 100000 + index * 10000,
    label: `15 min · ${100000 + index * 10000}đ`, action: 'add', disabled: true,
    description: 'A short supplementary treatment description.',
    fullDescription: 'A short supplementary treatment description. The full catalog explanation wraps across several lines on a narrow screen.',
  })),
];

for (const viewport of [{ width: 390, height: 844 }, { width: 1280, height: 800 }]) {
  test(`service catalog stays compact at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.addInitScript(() => localStorage.setItem('massage-booking-language', 'en'));
    await page.route('**/chat', async route => {
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
        success: true, session_id: 'compact-layout', message: 'Choose a service.', choices: catalog,
        booking_progress: { active: true, stage: 'service', details: {}, missing: ['service'], requires_confirmation: false },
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
      expect(box?.height).toBeLessThan(140);
    }
    const dialogBox = await dialog.boundingBox();
    expect(dialogBox!.x).toBeGreaterThanOrEqual(0);
    expect(dialogBox!.x + dialogBox!.width).toBeLessThanOrEqual(viewport.width);
    expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await primary.getByText('Details').first().click();
    await expect(primary.locator('details').first()).toHaveAttribute('open', '');
    await expect(primary.locator('details').first()).toContainText('More details are available on demand');
    await expect(primary.locator(':scope > div').first().getByText('A concise description of the treatment and its benefits.', { exact: true })).toHaveCount(0);
    const title = await primary.locator(':scope > div').first().locator('p').first().boundingBox();
    const expanded = await primary.locator('details').first().locator('p').boundingBox();
    const prices = await primary.locator('[role="group"]').first().boundingBox();
    expect(expanded!.y).toBeGreaterThanOrEqual(title!.y + title!.height);
    expect(prices!.y).toBeGreaterThanOrEqual(expanded!.y + expanded!.height);
    await addons.getByText('Details').first().click();
    await expect(addons.locator(':scope > div').first().getByText('A short supplementary treatment description.', { exact: true })).toHaveCount(0);
    const addonDescription = await addons.locator('details p').first().boundingBox();
    const addonPrices = await addons.locator('[role="group"]').first().boundingBox();
    expect(addonPrices!.y).toBeGreaterThanOrEqual(addonDescription!.y + addonDescription!.height);
    expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  });

  test(`service selection stays unified at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.addInitScript(() => localStorage.setItem('massage-booking-language', 'en'));
    let selectedMain = false;
    let selectedAddon = false;
    let selectingServices = true;
    await page.route('**/chat', async route => {
      const body = route.request().postDataJSON();
      if (body.choice?.type === 'service') selectedMain = true;
      if (body.choice?.type === 'addon') selectedAddon = body.choice.action === 'add';
      if (body.choice?.type === 'service_confirmation') selectingServices = false;
      if (body.message === 'change service') selectingServices = true;
      const choices = catalog.map(option => option.type === 'addon' ? {
        ...option, disabled: !selectedMain, selected: selectedAddon && option.courseId === 10,
        action: selectedAddon && option.courseId === 10 ? 'remove' : 'add',
      } : { ...option, selected: selectedMain && option.courseId === 1 });
      if (selectedMain) choices.push({ type: 'service_confirmation', label: 'Confirm services' } as typeof choices[number]);
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
        success: true, session_id: 'unified-layout', message: selectingServices ? 'Review services.' : 'What date would you like?',
        choices, booking_progress: { active: true, stage: selectingServices ? 'service' : 'details',
          details: selectedMain ? { service: 'Main service 1', add_ons: selectedAddon ? 'Add-on 1' : undefined,
            duration: selectedAddon ? 75 : 60,
            price_per_guest: selectedAddon ? 400000 : 300000 } : {},
          missing: ['date'], requires_confirmation: false },
      }) });
    });
    await page.goto(process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:3000');
    await page.getByRole('button', { name: 'Open chat' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.locator('textarea').fill('Book a massage');
    await dialog.locator('textarea').press('Enter');
    await dialog.getByRole('button', { name: /Main service 1, 60 min/ }).click();
    await expect(dialog.getByRole('button', { name: /Add Add-on 1/ })).toBeEnabled();
    await expect(dialog.getByRole('button', { name: 'Confirm services' })).toBeVisible();
    await expect(dialog.locator('[aria-current="step"]')).toContainText('service');
    await dialog.getByRole('button', { name: /Add Add-on 1/ }).click();
    await expect(dialog.getByRole('button', { name: /Remove Add-on 1/ })).toBeVisible();
    await expect(dialog.getByLabel('Booking progress')).toContainText('75 min');
    await dialog.getByRole('button', { name: 'Confirm services' }).click();
    await expect(dialog.locator('[aria-current="step"]')).toContainText('details');
    await expect(dialog.getByRole('region', { name: 'Primary service' })).toHaveCount(0);
    await expect(dialog.getByRole('region', { name: 'Additional services (Add-ons)' })).toHaveCount(0);
    const progress = dialog.getByLabel('Booking progress');
    await expect(progress).toContainText('+1 add-on');
    expect((await progress.boundingBox())!.height).toBeLessThan(100);
    const datePicker = dialog.getByLabel('Booking date');
    await expect(datePicker).toBeVisible();
    const logBox = await dialog.getByRole('log').boundingBox();
    const dateBox = await datePicker.boundingBox();
    expect(dateBox!.y).toBeGreaterThanOrEqual(logBox!.y);
    expect(dateBox!.y + dateBox!.height).toBeLessThanOrEqual(logBox!.y + logBox!.height);
    await dialog.getByRole('button', { name: 'Show details' }).click();
    await expect(dialog.getByLabel('Booking progress')).toContainText('Add-on 1');
    await dialog.getByRole('button', { name: 'Change service' }).click();
    await expect(dialog.getByRole('region', { name: 'Primary service' })).toBeVisible();
    await expect(dialog.getByRole('region', { name: 'Additional services (Add-ons)' })).toBeVisible();
    await expect(dialog.getByRole('button', { name: /Remove Add-on 1/ })).toHaveAttribute('aria-pressed', 'true');
    await dialog.getByRole('button', { name: 'Confirm services' }).click();
    await expect(dialog.getByRole('region', { name: 'Primary service' })).toHaveCount(0);
    await dialog.getByRole('button', { name: 'Show details' }).click();
    await expect(dialog.getByLabel('Booking progress')).toContainText('Add-on 1');
  });

  test(`confirmation shows full summary and scrolls step controls at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.addInitScript(() => localStorage.setItem('massage-booking-language', 'en'));
    let stage: 'service' | 'details' | 'time' | 'confirmation' = 'service';
    await page.route('**/chat', async route => {
      const body = route.request().postDataJSON();
      if (body.choice?.type === 'service_confirmation') stage = 'details';
      else if (body.message === '2099-01-02') stage = 'time';
      else if (body.choice?.type === 'time') stage = 'confirmation';

      const details = {
        shop: 'Quận 1 Spa',
        service: 'Main service 1',
        add_ons: 'Add-on 1',
        duration: 75,
        ...(stage === 'time' || stage === 'confirmation' ? { date: '2099-01-02', people: 2 } : {}),
        ...(stage === 'confirmation' ? {
          time: '17:00',
          therapist: 'Aiko Tanaka',
          phone: '0901234567',
          total_price: 800000,
        } : {}),
      };
      const choices = stage === 'service'
        ? [
            ...catalog.map(option => ({ ...option, disabled: false, selected: option.courseId === 1 || option.courseId === 10 })),
            { type: 'service_confirmation', label: 'Confirm services' },
          ]
        : stage === 'time'
        ? ['09:00', '10:00', '13:00', '14:00', '17:00', '18:00'].map(startTime => ({
            type: 'time', date: '2099-01-02', startTime, label: startTime,
          }))
        : stage === 'confirmation'
        ? [
            { type: 'confirmation', action: 'confirm', label: 'Confirm booking' },
            { type: 'confirmation', action: 'cancel', label: 'Cancel' },
          ]
        : [];
      const filler = Array.from({ length: 8 }, (_, i) => `Step note ${i + 1}: please review carefully.`).join('\n');
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
        success: true,
        session_id: 'scroll-confirm-layout',
        message: `${filler}\nCurrent stage: ${stage}`,
        choices,
        booking_progress: {
          active: true,
          stage,
          details,
          missing: stage === 'details' ? ['date'] : stage === 'time' ? ['time'] : [],
          requires_confirmation: stage === 'confirmation',
        },
      }) });
    });

    await page.goto(process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:3000');
    await page.getByRole('button', { name: 'Open chat' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.locator('textarea').fill('Book a massage');
    await dialog.locator('textarea').press('Enter');
    await dialog.getByRole('button', { name: 'Confirm services' }).click();

    const log = dialog.getByRole('log');
    const datePicker = dialog.getByLabel('Booking date');
    await expect(datePicker).toBeVisible();
    expect(await log.evaluate(el => el.scrollHeight > el.clientHeight)).toBe(true);
    const logBox = await log.boundingBox();
    const dateBox = await datePicker.boundingBox();
    expect(dateBox!.y).toBeGreaterThanOrEqual(logBox!.y - 1);
    expect(dateBox!.y + dateBox!.height).toBeLessThanOrEqual(logBox!.y + logBox!.height + 1);

    await dialog.getByLabel('Date', { exact: true }).fill('2099-01-02');
    await dialog.getByRole('button', { name: 'Choose date' }).click();

    const timeChoices = dialog.getByLabel('Booking choices');
    await expect(timeChoices).toBeVisible();
    const progress = dialog.getByLabel('Booking progress');
    await expect(progress).toContainText('+1 add-on · 75 min');
    await expect(dialog.getByLabel('Booking steps')).toHaveCount(0);
    const timeBox = await timeChoices.boundingBox();
    expect(timeBox!.y).toBeGreaterThanOrEqual(logBox!.y - 1);
    expect(timeBox!.y).toBeLessThan(logBox!.y + logBox!.height);

    await dialog.getByRole('button', { name: '17:00', exact: true }).click();
    await expect(dialog.getByLabel('Booking steps')).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'Show details' })).toHaveCount(0);
    await expect(progress).toContainText('Quận 1 Spa');
    await expect(progress).toContainText('Add-on 1');
    await expect(progress).toContainText('Aiko Tanaka');
    await expect(progress).toContainText('800,000');
    await expect(dialog.getByRole('button', { name: 'Change branch' })).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'Change service' })).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'Change date' })).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'Change staff' })).toBeVisible();

    const progressBox = await progress.boundingBox();
    expect(progressBox!.y).toBeGreaterThanOrEqual(logBox!.y - 1);
    expect(progressBox!.y).toBeLessThan(logBox!.y + logBox!.height);
  });
}
