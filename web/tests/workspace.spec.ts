import { test, expect, type Page, type Locator } from '@playwright/test';

const order = (page: Page) =>
  page.locator('.pane').evaluateAll((els) => els.map((el) => el.getAttribute('data-panel')));
const width = (panel: Locator) => panel.evaluate((el) => el.getBoundingClientRect().width);
async function drag(page: Page, control: Locator, dx: number) {
  const rect = (await control.boundingBox())!;
  const x = rect.x + rect.width / 2,
    y = rect.y + rect.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + dx, y, { steps: 8 });
  await page.mouse.up();
}

test('panels move and resize independently, persist after reload, and reset', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => {
    if (['error', 'warning'].includes(m.type())) errors.push(m.text());
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  const queue = page.locator('#panel-queue');
  const chat = page.locator('#panel-conversation');
  const timeline = page.locator('#panel-timeline');
  await expect(queue).toBeVisible();
  await expect(page.locator('.thread')).toBeVisible();
  const original = await width(queue);
  const initialRight = await width(timeline);
  const divider = page.getByRole('separator');
  await drag(page, divider.first(), 80);
  expect(await width(queue)).toBeCloseTo(original + 80, 0);
  expect(await width(timeline)).toBeCloseTo(initialRight, 0);
  await drag(page, divider.last(), -70);
  expect(await width(timeline)).toBeCloseTo(initialRight + 70, 0);
  const draft = page.getByPlaceholder('Reply as customer…');
  await page.locator('.tabs button').nth(2).click();
  await page.locator('.row').first().click();
  await draft.fill('Keep this draft');
  const selected = await page.locator('.identity small').innerText();
  await drag(page, timeline.locator('.grip'), -850);
  expect(await order(page)).toEqual(['timeline', 'queue', 'conversation']);
  expect(await width(timeline)).toBeCloseTo(initialRight + 70, 0);
  await expect(draft).toHaveValue('Keep this draft');
  await expect(page.locator('.identity small')).toHaveText(selected);
  await chat.locator('.grip').press('ArrowLeft');
  expect(await order(page)).toEqual(['timeline', 'conversation', 'queue']);
  await divider.first().press('ArrowLeft');
  expect(await width(timeline)).toBeCloseTo(initialRight + 54, 0);
  await page.reload();
  await expect(queue).toBeVisible();
  expect(await order(page)).toEqual(['timeline', 'conversation', 'queue']);
  expect(await width(timeline)).toBeCloseTo(initialRight + 54, 0);
  await page.setViewportSize({ width: 802, height: 840 });
  await expect(page.locator('.thread')).toBeVisible();
  expect(await width(chat)).toBeGreaterThanOrEqual(316);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(802);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(divider.first()).toBeHidden();
  await expect(queue).toBeVisible();
  await page.locator('.row').first().click();
  await page.getByRole('button', { name: 'Shipment details' }).click();
  await expect(timeline).toBeVisible();
  await page.getByRole('button', { name: 'Back to inbox' }).click();
  await expect(queue).toBeVisible();
  await expect(timeline).toBeHidden();
  await page.setViewportSize({ width: 1440, height: 900 });
  await queue.locator('.grip').click();
  await page.getByRole('button', { name: 'Reset layout' }).click();
  expect(await order(page)).toEqual(['queue', 'conversation', 'timeline']);
  expect(await width(queue)).toBeCloseTo(original, 0);
  await drag(page, divider.first(), -400);
  expect(await width(queue)).toBeCloseTo(220, 0);
  await divider.first().dblclick();
  expect(await width(queue)).toBeCloseTo(original, 0);
  expect(errors).toEqual([]);
});
