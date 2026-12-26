import { test, expect, type Page } from '@playwright/test';

test('Telegram header creates a scoped invite on desktop and narrow screens', async ({ page }) => {
  await page.goto('/');
  const trigger = page.getByRole('button', { name: 'Try Telegram' });
  await expect(trigger).toBeVisible();
  const logo = trigger.locator('img');
  await expect
    .poll(() => logo.evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0);
  for (const width of [1440, 1260, 1151, 1080, 931, 795, 768, 390, 360, 320]) {
    await page.setViewportSize({ width, height: 812 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    expect(overflow, 'header at ' + width).toBeLessThanOrEqual(0);
  }
  if (process.env.DEMO_SHOTS)
    await page.screenshot({ path: process.env.DEMO_SHOTS + '/tg-mobile.png' });
  await trigger.click();
  const dialog = page.getByRole('dialog', { name: 'Try Telegram' });
  if (process.env.DEMO_SHOTS)
    await page.screenshot({ path: process.env.DEMO_SHOTS + '/tg-dialog.png' });
  await dialog.getByLabel('New demo case').selectOption('COD_NOT_READY');
  await dialog.getByRole('button', { name: 'Create case and link' }).click();
  const link = dialog.getByRole('link', { name: 'Open Telegram' });
  await expect(link).toHaveAttribute('href', /^https:\/\/t\.me\/[\w]+\?start=[\w-]{32}$/);
  await expect(link).toHaveAttribute('rel', 'noreferrer');
  await expect(dialog).toContainText('UPI link bhej do');
  await dialog.getByRole('button', { name: 'Close' }).click();
  await expect(page.getByPlaceholder('Reply as customer…')).toBeVisible();
  await trigger.click();
  await dialog.getByRole('button', { name: /Link selected case/ }).click();
  await expect(link).toBeVisible();
  await dialog.getByRole('button', { name: 'Close' }).click();
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(page.locator('.row')).toHaveCount(17);
});

const sid = 'AC' + 'b'.repeat(32),
  secret = 'c'.repeat(32);
const from = '+12025550154',
  to = '+12025550155';
async function fill(page: Page, trial = false) {
  await page.locator('#sid').fill(sid);
  await page.locator('#token').fill(secret);
  if (trial) {
    await page.getByLabel('Twilio trial number').fill(from);
    await page.getByLabel('Your verified phone number').fill(to);
  }
}

test('Twilio secrets stay out of the desk and the test path uses fixed numbers', async ({
  page,
}) => {
  const leaked: string[] = [];
  page.on('request', (r) => {
    if (new URL(r.url()).host === 'api.twilio.com') return;
    const fields = r.url() + r.postData() + JSON.stringify(r.headers());
    if ([sid, secret, btoa(sid + ':' + secret)].some((part) => fields.includes(part)))
      leaked.push('credential in request');
  });
  let calls = 0;
  await page.route('https://api.twilio.com/**', async (route) => {
    const r = route.request();
    expect(r.method()).toBe('POST');
    expect(r.url()).toBe('https://api.twilio.com/2010-04-01/Accounts/' + sid + '/Calls.json');
    expect(r.headers()['authorization']).toBe('Basic ' + btoa(sid + ':' + secret));
    const body = new URLSearchParams(r.postData()!);
    expect(body.get('From')).toBe('+15005550006');
    expect(body.get('To')).toBe('+12025550123');
    calls++;
    await route.fulfill({
      status: 201,
      json: { sid: 'CA' + 'd'.repeat(32), account_sid: sid, status: 'queued' },
    });
  });
  await page.goto('/');
  await page.getByRole('link', { name: 'Settings' }).click();
  await expect(page).toHaveURL(/\/settings$/);
  if (process.env.DEMO_SHOTS)
    await page.screenshot({ path: process.env.DEMO_SHOTS + '/settings.png' });
  await page.setViewportSize({ width: 320, height: 710 });
  await fill(page);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - innerWidth),
  ).toBeLessThanOrEqual(0);
  await page.getByRole('button', { name: 'Run API simulation' }).click();
  await expect(page.getByRole('status')).toContainText('No phone was called');
  await expect(page.locator('#token')).toHaveValue('');
  await expect(page.locator('#sid')).toHaveValue('');
  expect(calls).toBe(1);
  const stored = await page.evaluate(() => JSON.stringify([sessionStorage, localStorage]));
  expect(stored).not.toContain(secret);
  expect(stored).not.toContain(sid);
  await page.getByRole('link', { name: 'Back to inbox' }).click();
  await expect(page.locator('.row')).toHaveCount(16);
  expect(leaked).toEqual([]);
});

test('real trial call needs consent, excludes paid accounts and never retries a lost response', async ({
  page,
}) => {
  let trial = false;
  let checked = 0,
    calls = 0;
  await page.route('https://api.twilio.com/**', async (route) => {
    const r = route.request();
    if (r.method() === 'GET') {
      checked++;
      return route.fulfill({ json: { type: trial ? 'Trial' : 'Full', sid, status: 'active' } });
    }
    const body = new URLSearchParams(r.postData()!);
    expect(body.get('From')).toBe(from);
    expect(body.get('To')).toBe(to);
    expect(body.get('TimeLimit')).toBe('30');
    expect(body.get('Twiml')).toContain('test reminder');
    calls++;
    if (calls === 1) return route.abort('timedout');
    await route.fulfill({
      status: 201,
      json: { sid: 'CA' + 'e'.repeat(32), account_sid: sid, status: 'queued' },
    });
  });
  await page.goto('/settings');
  await page.getByRole('button', { name: 'Trial call', exact: true }).click();
  const call = page.getByRole('button', { name: 'Call my verified phone' });
  const consent = page.getByRole('checkbox');
  await fill(page, true);
  await call.click();
  expect(checked).toBe(0);
  await consent.check();
  await call.click();
  await expect(page.getByRole('status')).toContainText('Only active trial accounts');
  expect(calls).toBe(0);
  await expect(consent).not.toBeChecked();
  trial = true;
  await fill(page, true);
  await consent.check();
  await call.click();
  await expect(page.getByRole('status')).toContainText('No automatic retry');
  expect(calls).toBe(1);
  await expect(page.locator('#token')).toHaveValue('');
  await expect(page.locator('#to')).toHaveValue('');
  await fill(page, true);
  await consent.check();
  await call.click();
  await expect(page.getByRole('status')).toContainText('Twilio accepted the call');
  expect(calls).toBe(2);
});
