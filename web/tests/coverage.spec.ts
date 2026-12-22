import { test, expect } from '@playwright/test';

test('desk coverage is read-only and clears the previous verdict on edit', async ({ page }) => {
  const { cases } = await (await page.request.get('/api/ops')).json();
  const { id } = cases.find((row: { issue: string }) => row.issue === 'ADDRESS_ISSUE');
  const path = '/api/ops/' + id;
  const before = await (await page.request.get(path)).json();
  await page.goto('/');
  await page.getByPlaceholder(/Search shipments/).fill(before.awb);
  await page.locator('.row').click();
  const check = page.locator('.pin-check');
  await check.locator('summary').click();
  await expect(check).toContainText('test PINs only');
  const input = check.getByLabel('Pincode');
  await input.fill('000000');
  await expect(check.getByRole('button')).toBeDisabled();
  await input.fill('999999');
  await check.getByRole('button').click();
  await expect(check.getByRole('status')).toHaveText('Outside delivery area');
  await input.fill('560001');
  await expect(check.getByRole('status')).toBeEmpty();
  await input.press('Enter');
  await expect(check.getByRole('status')).toHaveText('Delivery available');
  expect((await (await page.request.get(path)).json()).version).toBe(before.version);
  await page.route('**/api/ops/serviceability', (route) =>
    route.fulfill({ json: { serviceable: null } }),
  );
  await check.getByRole('button').click();
  await expect(check.getByRole('status')).toContainText('Coverage unavailable');
});
