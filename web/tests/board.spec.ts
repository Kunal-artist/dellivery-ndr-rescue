import { test, expect } from '@playwright/test';
import { activityBins, initialPeriod, category } from '../src/activityData';
import type { Item } from '../src/data';

test('activity intervals use the actual event times and respect the range', () => {
  const now = Date.parse('2026-12-21T12:05:00+05:30') / 1000;
  const rows = [
    { opened: now - 21601, resolved: now - 3600 },
    { opened: now - 21600, resolved: null },
    { opened: now, resolved: now + 1 },
  ] as Item[];
  expect(initialPeriod(rows, now)).toBe(0);
  expect(initialPeriod(rows, now + 3600 * 12)).toBe(1);
  expect(initialPeriod(rows, now + 86400 * 3)).toBe(2);
  expect(initialPeriod(rows, now + 86400 * 9)).toBe(3);
  const data = activityBins(rows, 0, now);
  expect(data[0]).toMatchObject({ label: '06:00', opened: 1 });
  expect(data[5].resolved).toBe(1);
  expect(data[6]).toMatchObject({ label: '12:00', opened: 1, resolved: 0 });
  expect(category({ status: 'stopped', sync_issue: true } as Item)).toEqual(2);
});
test('Activity board opens, filters and links to the selected shipment', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => {
    if (['error', 'warning'].includes(m.type())) errors.push(m.text());
  });
  await page.goto('/');
  await expect(page).toHaveTitle(/Rescue/);
  await page.getByRole('button', { name: 'Activity' }).click();
  await expect(page.locator('.ring strong')).toBeVisible();
  await expect(page.locator('.activity').first()).toBeVisible();
  const n = Number(await page.locator('.ring strong').innerText());
  const totals = await page.locator('.status-key b').allInnerTexts();
  expect(totals.reduce((a, b) => a + Number(b), 0)).toBe(n);
  await page.evaluate(() => document.fonts.ready);
  for (const width of [1450, 390, 320]) {
    await page.setViewportSize({ width, height: width > 900 ? 940 : 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width,
    );
    expect(
      await page.locator('.report').evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBeTruthy();
    if (process.env.BOARD_SHOTS)
      await page.screenshot({ path: process.env.BOARD_SHOTS + '/activity-' + width + '.png' });
  }
  await page.setViewportSize({ width: 1280, height: 850 });
  await page.getByLabel('Activity period').selectOption('2');
  await expect(page.locator('.point')).toHaveCount(8);
  await page.locator('.point').first().focus();
  await expect(page.locator('.chart-tip')).toContainText('IST');
  await page.locator('.status-key button').first().click();
  await expect(page.locator('.activity')).toHaveCount(Number(totals[0]));
  await page.locator('.clear-group').click();
  await page.getByLabel('Search cases').fill('Aarav Sharma');
  await expect(page.locator('.activity')).toHaveCount(1);
  await page.locator('.activity').click();
  await expect(page.locator('.thread')).toContainText('Aarav Sharma');
  expect(errors).toEqual([]);
});
