import { test, expect } from '@playwright/test';

test('the desk rings a silent chat, plays all prompts and hands a draft to chat', async ({
  page,
  context,
}) => {
  const errors: string[] = [];
  context.on('weberror', (e) => errors.push(e.error().message));
  context.on('console', (m) => {
    if (['error', 'warning'].includes(m.type())) errors.push(m.text());
  });
  const cid = (
    await (
      await page.request.post('/api/ops', { data: { reason: 'CUSTOMER_NOT_REACHABLE' } })
    ).json()
  ).id;
  const detail = await (await page.request.get('/api/ops/' + cid)).json();
  await page.goto('/');
  await page.getByPlaceholder(/Search shipments/).fill(detail.awb);
  await page.locator('.row').click();
  const customer = await context.newPage();
  await customer.setViewportSize({ width: 390, height: 844 });
  await customer.goto('/chat#' + detail.token);
  await expect(customer.getByPlaceholder('Message')).toBeVisible();
  await page.getByRole('button', { name: 'Demo voice call' }).click();
  await expect(page.getByText(/Ringing customer chat/)).toBeVisible();
  const dialog = customer.getByRole('dialog', { name: 'Dellivery voice call' });
  await expect(dialog).toBeVisible({ timeout: 9000 });
  if (process.env.BOARD_SHOTS)
    await customer.screenshot({ path: process.env.BOARD_SHOTS + '/incoming.png' });
  await dialog.getByRole('button', { name: 'Answer' }).click();
  for (const lang of ['en', 'hinglish', 'ta', 'hi']) {
    await dialog.getByLabel('Voice language').selectOption(lang);
    const audio = dialog.locator('audio');
    await expect(audio).toHaveAttribute('src', new RegExp('/' + lang + '-'));
    await expect
      .poll(() =>
        audio.evaluate((a: HTMLAudioElement) => a.duration > 8 && a.currentTime > 0 && !a.paused),
      )
      .toBeTruthy();
  }
  if (process.env.BOARD_SHOTS)
    await customer.screenshot({ path: process.env.BOARD_SHOTS + '/answered.png' });
  await dialog.getByRole('button', { name: /नया समय/ }).click();
  await expect(dialog).toHaveCount(0);
  await expect(customer.locator('.bubble').last()).toContainText(/[\u0900-\u097f]/);
  await expect(page.locator('.info')).toContainText('Voice requested another attempt', {
    timeout: 9000,
  });
  const after = await (await page.request.get('/api/ops/' + cid)).json();
  expect(after.operations).toEqual([]);
  expect(after.lang).toBe('hi');
  expect(errors).toEqual([]);
});
test('phone key zero opts out and reload cannot replay a call', async ({ page }) => {
  const id = (
    await (
      await page.request.post('/api/ops', { data: { reason: 'COD_NOT_READY', lang: 'ta' } })
    ).json()
  ).id;
  const path = '/api/ops/' + id;
  const c = await (await page.request.post(path + '/voice', { data: { text: 'demo' } })).json();
  await page.goto('/chat#' + c.token);
  await page.getByRole('button', { name: 'ஏற்கவும்' }).click();
  await page.getByRole('button', { name: /செய்திகளை/ }).click();
  await expect(page.getByText('Opted out', { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText('Opted out', { exact: true })).toBeVisible();
  expect(
    (await (await page.request.get(path)).json()).operations.map(
      (op: { action: string }) => op.action,
    ),
  ).toEqual(['opt_out']);
});
