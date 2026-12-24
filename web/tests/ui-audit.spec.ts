import { test, expect, type Page } from '@playwright/test';
import { costs, metrics, type Item } from '../src/data';

async function create(page: Page, lang = 'en') {
  const response = await page.request.post('/api/ops', { data: { reason: 'COD_NOT_READY', lang } });
  const { id } = await response.json();
  return (await page.request.get('/api/ops/' + id)).json();
}
const row = (page: Page, awb: string) => page.locator('.row').filter({ hasText: awb.slice(-6) });
const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

test('slow reads settle and errors keep the last inbox', async ({ page }) => {
  let active = 0,
    peak = 0,
    calls = 0;
  await page.route('**/api/ops', async (route) => {
    peak = Math.max(peak, ++active);
    const n = ++calls;
    try {
      await delay(3500);
      if (n === 2) await route.fulfill({ status: 503, json: { detail: 'simulated outage' } });
      else await route.continue();
    } finally {
      active--;
    }
  });
  await page.goto('/');
  await expect(page.locator('.row').first()).toBeVisible({ timeout: 6500 });
  await expect(page.getByText(/last sync/i).first()).toBeVisible();
  await expect(page.getByText(/retrying/i).first()).toBeVisible({ timeout: 10000 });
  await expect(page.locator('.row').first()).toBeVisible();
  await expect(page.getByText(/retrying/i)).toHaveCount(0, { timeout: 10000 });
  expect(peak).toBe(1);
});

test('320px account access and sign-out', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.route('**/api/ops', (route) =>
    route.request().headers().authorization === 'Bearer demo-operator'
      ? route.continue()
      : route.fulfill({ status: 401, json: { detail: 'login' } }),
  );
  await page.goto('/');
  await page.getByLabel('Operator token').fill('demo-operator');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Rescue inbox' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.getByRole('button', { name: 'Account' }).press('Enter');
  await page.getByRole('button', { name: 'Sign out' }).press('Enter');
  await expect(page.getByLabel('Operator token')).toBeVisible();
});

test('mobile back closes details and STOP preserves the last active case', async ({
  page,
  context,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const a = await create(page),
    b = await create(page);
  await page.goto('/');
  await page.getByRole('button', { name: /^Active \(/ }).click();
  await row(page, a.awb).click();
  await page.getByRole('button', { name: 'Shipment details' }).click();
  await expect(page.getByRole('heading', { name: 'Timeline' })).toBeVisible();
  await page.getByRole('button', { name: 'Back to inbox' }).click();
  await expect(page.locator('.info')).not.toBeVisible();
  await row(page, b.awb).click();
  await expect(page.locator('.thread')).toContainText(b.awb);
  const stop = async (c: { token: string; awb: string }) => {
    const customer = await context.newPage();
    await customer.goto('/chat#' + c.token);
    await customer.getByPlaceholder('Message').fill('STOP');
    await customer.getByRole('button', { name: 'Send message' }).click();
    await expect(customer.getByText('Opted out', { exact: true })).toBeVisible();
    await expect(page.locator('.thread')).toContainText('Opted out', { timeout: 9000 });
    await expect(page.locator('.thread')).toContainText(c.awb);
    await expect(page.getByText(/outside this queue/i)).toBeVisible({ timeout: 9000 });
    if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + '/mobile.png' });
    await page.getByRole('button', { name: 'Back to inbox' }).click();
    await customer.close();
  };
  await stop(b);
  await page.getByPlaceholder(/Search shipments/).fill(a.awb);
  await row(page, a.awb).click();
  await stop(a);
  await expect(page.getByText('No matching shipments')).toBeVisible();
});

test('late reply never takes over another case or its draft', async ({ page }) => {
  const a = await create(page),
    b = await create(page);
  await page.goto('/');
  await row(page, a.awb).click();
  const input = page.getByPlaceholder('Reply as customer…');
  await expect(page.locator('.thread')).toContainText(a.awb);
  let unblock!: () => void;
  const blocked = new Promise<void>((ok) => (unblock = ok));
  await page.route(
    '**/simulate',
    async (route) => {
      await blocked;
      await route.continue();
    },
    { times: 1 },
  );
  await input.fill('pay online');
  await input.press('Enter');
  await row(page, b.awb).click();
  await expect(page.locator('.thread')).toContainText(b.awb);
  await input.fill('my draft');
  const done = page.waitForResponse((r) => r.url().endsWith('/simulate'));
  unblock();
  await done;
  await expect(row(page, a.awb)).toBeVisible();
  await expect(input).toHaveValue('my draft');
  await expect(page.locator('.thread')).toContainText(b.awb);
  await row(page, a.awb).click();
  await expect(page.locator('.thread')).toContainText('payment link?');
  await row(page, b.awb).click();
  await expect(input).toHaveValue('my draft');
});

test('failed customer text survives reads and a lost confirmation is reconciled', async ({
  page,
}) => {
  const c = await create(page);
  await page.goto('/chat#' + c.token);
  const field = page.getByPlaceholder('Message');
  const ids: string[] = [];
  let posts = 0;
  await page.route('**/api/chat', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    ids.push(route.request().postDataJSON().client_id);
    posts++;
    if (posts === 1) return route.fulfill({ status: 503, json: { detail: 'unavailable' } });
    if (posts === 3) {
      await route.fetch();
      return route.abort();
    }
    return route.continue();
  });
  await field.fill('pay online');
  await field.press('Enter');
  await field.fill('second draft');
  const retry = page.getByRole('button', { name: 'Retry', exact: true });
  await expect(retry).toBeVisible();
  await page.waitForResponse(
    (r) => r.url().endsWith('/api/chat') && r.request().method() === 'GET',
  );
  await expect(retry).toBeVisible();
  await expect(page.getByText('pay online', { exact: true })).toBeVisible();
  await retry.click();
  await expect(page.getByText(/request a payment link/)).toBeVisible();
  expect(ids[0]).toBeTruthy();
  expect(ids[0]).toEqual(ids[1]);
  await expect(field).toHaveValue('second draft');
  await field.fill('yes');
  await field.press('Enter');
  await expect(page.getByPlaceholder('Request a correction…')).toBeVisible({ timeout: 9000 });
  await expect(retry).not.toBeVisible();
  const check = await (await page.request.get('/api/ops/' + c.id)).json();
  expect(check.operations).toHaveLength(1);
  expect(posts).toBe(3);
});

test('repeated AWB uses the current attempt for all analytics', async ({ page }) => {
  const c = await create(page);
  await page.route('**/api/ops', (r) =>
    r.fulfill({
      json: {
        demo: true,
        templates: {},
        warnings: [],
        cases: [
          {
            ...c,
            id: 'old',
            opened: c.opened - 100,
            resolved: c.opened - 60,
            outcome: 'reattempt',
            status: 'resolved',
          },
          c,
        ],
      },
    }),
  );
  await page.goto('/');
  await page.getByRole('button', { name: 'Analytics' }).click();
  await expect(page.locator('.bar').filter({ hasText: 'Re-attempt' }).locator('b')).toHaveText('0');
  await expect(
    page.locator('.stats > div').filter({ hasText: 'Resolved' }).locator('strong'),
  ).toHaveText('0');
  await expect(page.locator('.finance strong')).toHaveText('—');
  await page.getByRole('button', { name: 'Filters' }).click();
  await page.getByRole('combobox', { name: 'Status' }).selectOption('resolved');
  await page.getByRole('button', { name: 'Apply filters' }).click();
  await expect(page.locator('.breakdowns')).toContainText('0 resolved across 0 contacted');
  await page.getByRole('button', { name: 'Activity' }).click();
  await expect(page.locator('.activity')).toHaveCount(1);
  await expect(page.locator('.activity')).toContainText('Historical');
});

test('booking consent, local reference and cost inputs are usable on mobile', async ({ page }) => {
  const rows = (await (await page.request.get('/api/ops')).json()).cases as Item[];
  const booking = rows.find((i) => i.outcome === 'reattempt')!;
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto('/');
  await row(page, booking.awb).click();
  await page.getByRole('button', { name: 'Shipment details' }).click();
  const verified = page.locator('.operation.verified');
  await expect(verified).toContainText(/\d{4}-\d{2}-\d{2} · (morning|afternoon|evening) IST/);
  await expect(verified).toContainText('Customer confirmed');
  await expect(verified).toContainText(/1 TMS call · Local ref [a-f0-9]{16}/);
  await page.getByRole('button', { name: 'Back to inbox' }).click();
  await page
    .locator('.row')
    .filter({ hasNotText: booking.awb.slice(-6) })
    .first()
    .click();
  await expect(page.locator('.thread')).not.toContainText(booking.awb);
  await expect(page.locator('.info')).not.toBeVisible();
  await page.setViewportSize({ width: 320, height: 720 });
  await page.getByRole('button', { name: 'Analytics' }).click();
  const rate = page.getByLabel('Messages unit cost');
  await rate.fill('25');
  await expect(page.getByText('Over ₹10 target')).toBeVisible();
  await rate.clear();
  await expect(page.locator('.finance strong')).toHaveText('—');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
});

test('costs include historical attempts and SLA excludes missing timestamps', () => {
  const first = {
    awb: 'A',
    opened: 1,
    contacted: true,
    resolved: 61,
    outcome: 'reattempt',
    outbound: 1,
    inferences: 1,
    takeovers: 1,
    contact_delay: 1800,
  } as Item;
  const history = [
    first,
    { ...first, awb: 'B', contact_delay: 1801 },
    { ...first, awb: 'C', contact_delay: null },
    { ...first, awb: 'C', opened: 2, resolved: null, outcome: null, contact_delay: null },
  ];
  expect(metrics(history)).toMatchObject({
    count: 3,
    resolved: 2,
    rescued: 2,
    timed: 2,
    onTime: 1,
  });
  expect(costs(history, history, ['1', '1', '1', '1'])).toMatchObject({ total: 16, perRescue: 8 });
  expect(costs(history, history, ['1', '', '1', '1']).perRescue).toBeNull();
  expect(costs(history, [history[3]], ['1', '1', '1', '1'])).toMatchObject({
    total: 8,
    perRescue: null,
  });
});

for (const lang of ['hi', 'ta'])
  test('localized operator preview and failed send in ' + lang, async ({ page }) => {
    const c = await create(page, lang);
    await page.goto('/');
    await row(page, c.awb).click();
    await page.getByRole('button', { name: 'Take over' }).click();
    await page.getByLabel('Approved replies').selectOption('checking');
    const preview = c.templates.checking;
    expect(preview).toMatch(lang === 'hi' ? /[\u0900-\u097f]/ : /[\u0b80-\u0bff]/);
    await expect(page.locator('.preview')).toContainText(preview);
    await page.route('**/reply', (route) => route.abort(), { times: 1 });
    await page.getByRole('button', { name: 'Send message' }).click();
    await expect(page.locator('.failure')).toContainText(preview);
    await page.getByRole('button', { name: 'Retry', exact: true }).click();
    await expect(page.locator('.bubble').last()).toContainText(preview);
    await expect(page.locator('.failure')).toHaveCount(0);
  });

test('failed opt-out remains in Needs ops with earlier shipment events and no takeover', async ({
  page,
}) => {
  const current = await create(page);
  const status = { status: 'stopped', sync_issue: true };
  await page.route('**/api/ops', async (route) => {
    const response = await route.fetch();
    const inbox = await response.json();
    Object.assign(
      inbox.cases.find((item: Item) => item.id === current.id),
      status,
    );
    await route.fulfill({ json: inbox });
  });
  await page.route('**/api/ops/' + current.id, (route) =>
    route.fulfill({
      json: {
        ...current,
        ...status,
        related: [
          {
            attempt: 1,
            status: 'closed',
            timeline: [
              { at: current.opened - 50, label: 'Superseded by a newer attempt', detail: '' },
            ],
          },
        ],
        operations: [{ action: 'opt_out', status: 'rejected', attempts: 1 }],
      },
    }),
  );
  await page.goto('/');
  await page.getByRole('button', { name: /^Needs ops/ }).click();
  const target = row(page, current.awb);
  await expect(target).toContainText('Verify opt-out');
  await target.click();
  await expect(page.locator('.info')).toContainText('Contact is blocked locally');
  await expect(page.getByRole('button', { name: 'Take over' })).toHaveCount(0);
  await page.locator('.other-attempt summary').click();
  await expect(page.locator('.other-attempt')).toContainText('Superseded by a newer attempt');
});

test('a customer can still opt out after a polite closure', async ({ page }) => {
  const c = await create(page);
  await page.goto('/chat#' + c.token);
  await page.getByPlaceholder('Message').fill('Go to hell');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.locator('.phone .foot')).toContainText('Closed');
  await page.getByRole('button', { name: 'Stop future messages' }).click();
  await expect(page.getByText('Opted out', { exact: true })).toBeVisible();
  const detail = await (await page.request.get('/api/ops/' + c.id)).json();
  expect(detail.operations.map((op: { action: string }) => op.action)).toEqual(['opt_out']);
});

test('operator can edit a rejected reply and the simulator keeps a resolved follow-up', async ({
  page,
}) => {
  const c = await create(page, 'hi');
  await page.goto('/');
  await row(page, c.awb).click();
  const input = page.getByPlaceholder('Reply as customer…');
  for (const text of ['payment link please', 'हाँ, लिंक भेज दो', 'धन्यवाद']) {
    await input.fill(text);
    await input.press('Enter');
    await expect(page.locator('.bubble').filter({ hasText: text })).toHaveCount(1);
  }
  await expect(page.locator('.info')).toContainText('1 TMS call');
  await input.fill('हाँ?');
  await input.press('Enter');
  await expect(page.locator('.info')).toContainText('Follow-up after confirmed change');
  await page.getByRole('button', { name: 'Take over' }).click();
  await page.getByRole('button', { name: 'Write a reply' }).click();
  const reply = page.getByLabel('Operator reply');
  await reply.fill('I promise a refund');
  await reply.press('Enter');
  await expect(page.locator('.failure')).toContainText('financial terms');
  await expect(page.locator('.bubble').filter({ hasText: 'refund' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Edit reply' }).click();
  await expect(reply).toHaveValue('I promise a refund');
  await reply.fill('क्या आपको डिलीवरी में मदद चाहिए?');
  await reply.press('Enter');
  await expect(page.locator('.bubble').last()).toContainText('मदद चाहिए');
  await expect(page.locator('.info')).toContainText('1 TMS call');
});
