import { test, expect } from '@playwright/test';

test('unchanged inbox stays visible, then a withdrawal in another tab clears a pending return', async ({
  page,
  context,
}) => {
  const errors: string[] = [];
  context.on('weberror', (e) => errors.push(e.error().message));
  context.on('console', (m) => {
    if (['error', 'warning'].includes(m.type())) errors.push(m.text());
  });
  const cid = (
    await (await page.request.post('/api/ops', { data: { reason: 'CUSTOMER_REFUSED' } })).json()
  ).id;
  const path = '/api/ops/' + cid;
  const detail = await (await page.request.get(path)).json();
  await page.goto('/');
  await expect(page).toHaveTitle(/Rescue/);
  await expect(page).toHaveURL('http://127.0.0.1:8096/');
  await page.getByPlaceholder(/Search shipments/).fill(detail.awb);
  await page.locator('.row').click();
  await page.waitForResponse((r) => r.url().endsWith('/api/ops') && r.status() === 304, {
    timeout: 12000,
  });
  await expect(page.locator('.row')).toBeVisible();
  const customer = await context.newPage();
  await customer.setViewportSize({ width: 390, height: 844 });
  await customer.goto('/chat#' + detail.token);
  const box = customer.getByPlaceholder('Message');
  await box.fill('return it');
  await box.press('Enter');
  await expect(customer.locator('.choices')).toBeVisible();
  await box.fill('mujhe aur msgs nahi chahiye, band karo');
  await box.press('Enter');
  await expect(customer.getByText('Opted out', { exact: true })).toBeVisible();
  await expect(page.locator('.row')).toContainText('Opted out', { timeout: 10000 });
  await expect(page.locator('.info')).toContainText('Opt-out requested', { timeout: 10000 });
  expect(
    (await (await page.request.get(path)).json()).operations.map(
      (op: { action: string }) => op.action,
    ),
  ).toEqual(['opt_out']);
  for (const [name, target] of [
    ['desk-optout', page],
    ['mobile-optout', customer],
  ] as const) {
    await expect(target.locator('vite-error-overlay')).toHaveCount(0);
    if (process.env.BOARD_SHOTS)
      await target.screenshot({ path: process.env.BOARD_SHOTS + '/' + name + '.png' });
  }
  expect(errors).toEqual([]);
});
