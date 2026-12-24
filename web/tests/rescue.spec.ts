import { test, expect } from '@playwright/test';

test('operator and mobile customer share one conversation', async ({ page, context }) => {
  test.setTimeout(100000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => {
    if (['warning', 'error'].includes(m.type())) errors.push(m.text());
  });
  await page.goto('/');
  await expect(page).toHaveTitle(/Rescue/);
  await page.getByRole('button', { name: /Aarav Sharma/ }).click();
  await expect(page.getByRole('heading', { name: 'Aarav Sharma' })).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + '/desk.png' });
  await page.getByRole('button', { name: 'Filters' }).click();
  await page.getByRole('combobox', { name: 'Brand' }).selectOption('Plum');
  await page.getByRole('button', { name: 'Apply filters' }).click();
  await expect(page.locator('.row')).toHaveCount(3);
  await page.getByRole('button', { name: 'New case' }).click();
  const modal = page.getByRole('dialog', { name: 'New case' });
  await expect(modal.getByRole('combobox')).toHaveCount(0);
  await modal.getByRole('button', { name: 'Cash unavailable' }).click();
  await expect(page.locator('dd').filter({ hasText: 'Cash unavailable' })).toBeVisible();
  await expect(page.getByPlaceholder('Reply as customer…')).toBeFocused();
  await expect(page.locator('.info')).toContainText('Auto-detect');
  await page.keyboard.type('UPI link bhej do');
  const composer = page.getByPlaceholder('Reply as customer…');
  // Keep the first reply in flight while the customer starts another message.
  let resume!: () => void;
  const pending = new Promise<void>((resolve) => (resume = resolve));
  await page.route(
    '**/simulate',
    async (route) => {
      await pending;
      await route.continue();
    },
    { times: 1 },
  );
  await page.keyboard.press('Enter');
  await expect(composer).toHaveValue('');
  await composer.fill('एक मिनट');
  resume();
  await expect(page.locator('.thread')).toContainText('link bhej dein');
  await expect(composer).toHaveValue('एक मिनट');
  await composer.clear();
  await expect(page.locator('.info')).toContainText('Hinglish');
  const [customer] = await Promise.all([
    context.waitForEvent('page'),
    page.getByRole('link', { name: 'Open customer chat' }).click(),
  ]);
  customer.on('pageerror', (e) => errors.push(e.message));
  await customer.setViewportSize({ width: 390, height: 844 });
  const send = async (text: string) => {
    await customer.getByPlaceholder('Message').fill(text);
    await customer.getByRole('button', { name: 'Send message' }).click();
    await expect(customer.getByText(text, { exact: true })).toBeVisible();
  };
  await page.getByRole('button', { name: 'Take over' }).click();
  await send('Can you help with payment?');
  await expect(page.getByText('Can you help with payment?')).toBeVisible();
  await page.getByLabel('Approved replies').selectOption('checking');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(customer.getByText(/checking your delivery/)).toBeVisible();
  await page.getByRole('button', { name: 'Write a reply' }).click();
  const operator = page.getByLabel('Operator reply');
  const note = 'Can you confirm which entrance the courier should use?';
  await operator.fill(note);
  await operator.press('Enter');
  await expect(customer.locator('.bubble').last()).toHaveText('Operator' + note, { timeout: 8000 });
  await page.getByText('Hand back').click();
  await expect(page.getByText('Take over')).toBeVisible();
  await send('Can I pay online instead?');
  if (process.env.SHOTS) await customer.screenshot({ path: process.env.SHOTS + '/chat.png' });
  await send('ஆம், லிங்க் அனுப்புங்கள்');
  await expect(page.locator('.info')).toContainText('Prepaid requested', { timeout: 8000 });
  await expect(page.locator('.info')).toContainText('1 TMS call');
  await expect(page.locator('.thread')).not.toContainText('Take over');
  const correction = customer.getByPlaceholder('Request a correction…');
  await correction.fill('Thanks!');
  await correction.press('Enter');
  await expect(customer.locator('.bubble').last()).toContainText('Thanks!');
  await expect(page.locator('.bubble').last()).toContainText('Thanks!', { timeout: 8000 });
  await correction.fill('Wait, I can pay cash now');
  await customer.getByRole('button', { name: 'Send message' }).click();
  await expect(customer.getByText(/No further change has been made/)).toBeVisible();
  await expect(page.locator('.info')).toContainText('Follow-up after confirmed change', {
    timeout: 8000,
  });
  await page.getByRole('button', { name: 'Take over' }).click();
  await page
    .getByLabel('Follow-up resolution')
    .selectOption({ label: 'Customer kept original instruction' });
  await page.getByRole('button', { name: 'Close follow-up' }).click();
  await expect(customer.getByPlaceholder('Request a correction…')).toBeVisible({ timeout: 8000 });
  await expect(page.locator('.info')).toContainText('1 TMS call');
  await customer.getByRole('button', { name: 'Stop future messages' }).click();
  await expect(customer.getByText('Opted out', { exact: true })).toBeVisible();
  await expect(customer.getByPlaceholder('Message')).toHaveCount(0);
  await page.getByRole('button', { name: 'Analytics' }).click();
  await expect(page.getByRole('heading', { name: 'Confirmed outcomes' })).toBeVisible();
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + '/analytics.png' });
  await page.getByRole('button', { name: 'Activity' }).click();
  await page.locator('.activity').first().click();
  await expect(page.getByRole('heading', { name: 'Rescue inbox' })).toBeVisible();
  await page.setViewportSize({ width: 360, height: 800 });
  await page.getByRole('button', { name: 'Inbox', exact: true }).click();
  await expect(page.getByPlaceholder(/Search shipments/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
  await page.locator('.row').first().click();
  await page.getByRole('button', { name: 'Shipment details' }).click();
  await expect(page.getByRole('heading', { name: 'Timeline' })).toBeVisible();
  await page.getByRole('button', { name: 'Back to inbox' }).click();
  await page.getByRole('button', { name: 'New case' }).click();
  await expect(modal.getByRole('button', { name: 'Order refused' })).toBeInViewport();
  await modal.getByRole('button', { name: 'Customer unreachable' }).click();
  await expect(page.getByPlaceholder('Reply as customer…')).toBeFocused();
  await page.getByPlaceholder('Reply as customer…').fill('வணக்கம்');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.locator('.thread .bubble').last()).toContainText('காலை');
  expect(errors).toEqual([]);
});
