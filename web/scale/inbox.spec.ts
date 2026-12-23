import { expect, test } from '@playwright/test';

test('two desks can read and filter 2,000 imported NDRs', async ({ browser }) => {
  const pages = await Promise.all([browser.newPage(), browser.newPage()]);
  await Promise.all(
    pages.map(async (page, i) => {
      const started = Date.now();
      const read = () =>
        page.waitForResponse((r) => r.url().endsWith('/api/ops') && (r.ok() || r.status() === 304));
      const initial = read();
      await page.goto('/');
      const payload = (await (await initial).body()).length;
      const refresh = read();
      await expect(page.locator('.row')).toHaveCount(2000, { timeout: 15000 });
      await expect(page.locator('.row').first()).toBeVisible();
      const first = Date.now() - started;
      const next = await refresh;
      await next.finished();
      expect(next.status()).toBe(304);
      expect(next.request().headers()['if-none-match']).toBeTruthy();
      expect(await page.locator('.row').count()).toBe(2000);
      const timing = next.request().timing();
      const query = page.getByPlaceholder(/Search shipments/);
      const searchStart = Date.now();
      await query.fill('DL9876543210');
      await expect(page.locator('.row')).toHaveCount(1);
      await page.locator('.row').click();
      await expect(page.locator('.thread')).toContainText('DL9876543210');
      console.log({
        desk: i + 1,
        bytes: payload,
        refreshStatus: next.status(),
        renderMs: first,
        refreshMs: Math.round(timing.responseEnd),
        searchAndSelectMs: Date.now() - searchStart,
      });
      await page.close();
    }),
  );
});
