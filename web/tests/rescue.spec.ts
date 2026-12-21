import { test, expect } from '@playwright/test';

test('operator and mobile customer share one conversation', async ({ page, context }) => {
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
  await page.getByRole('combobox', { name: 'Failure reason' }).selectOption('COD_NOT_READY');
  await page.getByText('Start conversation').click();
  await expect(page.locator('dd').filter({ hasText: 'Cash unavailable' })).toBeVisible();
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
  await page.getByText('Hand back').click();
  await expect(page.getByText('Take over')).toBeVisible();
  await send('Can I pay online instead?');
  if (process.env.SHOTS) await customer.screenshot({ path: process.env.SHOTS + '/chat.png' });
  await send('yes');
  await expect(page.locator('.info')).toContainText('Prepaid requested', { timeout: 8000 });
  await expect(page.locator('.info')).toContainText('1 TMS call');
  await expect(page.locator('.thread')).not.toContainText('Take over');
  await customer.getByRole('button', { name: 'Stop future messages' }).click();
  await expect(customer.getByText('Opted out', { exact: true })).toBeVisible();
  await expect(customer.getByPlaceholder('Message')).toHaveCount(0);
  await page.getByRole('button', { name: 'Analytics' }).click();
  await expect(page.getByRole('heading', { name: 'Confirmed outcomes' })).toBeVisible();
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
  expect(errors).toEqual([]);
});
