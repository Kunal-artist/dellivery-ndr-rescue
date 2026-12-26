import { test, expect, type Page } from '@playwright/test';

async function create(page: Page, reason: string) {
  await page.getByRole('button', { name: 'New case' }).click();
  await page.getByRole('dialog').getByRole('button', { name: reason }).click();
  await expect(page.getByPlaceholder('Reply as customer…')).toBeFocused();
}

test('two fresh browsers get private desks, anonymous access and independent chat links', async ({
  page,
  browser,
  baseURL,
}) => {
  const second = await browser.newContext({
    baseURL,
    viewport: { width: 320, height: 760 },
  });
  const other = await second.newPage();
  const errors: string[] = [];
  for (const p of [page, other]) {
    p.on('pageerror', (e) => errors.push(e.message));
    await p.goto('/');
    await expect(p.getByRole('heading', { name: 'Rescue inbox' })).toBeVisible();
    await expect(p.getByLabel('Operator token')).toHaveCount(0);
    await expect(p.locator('.row')).toHaveCount(16);
    await expect(p.getByRole('button', { name: 'Demo options' })).toBeVisible();
    expect(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  }
  if (process.env.DEMO_SHOTS) {
    await page.screenshot({ path: process.env.DEMO_SHOTS + '/desk.png' });
    await other.screenshot({ path: process.env.DEMO_SHOTS + '/mobile.png' });
  }
  const pin = page.locator('.pin-check');
  await pin.locator('summary').click();
  await pin.getByLabel('Pincode').fill('560001');
  await pin.getByRole('button').click();
  await expect(pin.getByRole('status')).toHaveText('Delivery available');
  await create(page, 'Cash unavailable');
  const editor = page.getByPlaceholder('Reply as customer…');
  for (const msg of ['UPI link bhej do', 'हाँ, लिंक भेज दो']) {
    await editor.fill(msg);
    await editor.press('Enter');
    await expect(page.locator('.bubble').filter({ hasText: msg })).toHaveCount(1);
  }
  await expect(page.locator('.info')).toContainText('1 TMS call');
  await expect(page.locator('.row')).toHaveCount(17);
  await other.reload();
  await expect(other.locator('.row')).toHaveCount(16);
  await page.reload();
  await expect(page.locator('.row')).toHaveCount(17);
  for (const [name, selector] of [
    ['Activity', '.ring strong'],
    ['Analytics', '.breakdowns'],
  ]) {
    await page.getByRole('button', { name }).click();
    await expect(page.locator(selector).first()).toBeVisible();
  }
  await page.getByRole('button', { name: 'Inbox', exact: true }).click();
  await create(page, 'Customer unreachable');
  const [customer] = await Promise.all([
    page.context().waitForEvent('page'),
    page.getByRole('link', { name: 'Open customer chat' }).click(),
  ]);
  await customer.setViewportSize({ width: 390, height: 844 });
  await expect(customer.getByPlaceholder('Message')).toBeVisible();
  await page.getByRole('button', { name: 'Demo voice call' }).click();
  const call = customer.getByRole('dialog', { name: 'Dellivery voice call' });
  await call.getByRole('button', { name: 'Answer' }).click();
  await call.getByLabel('Voice language').selectOption('hi');
  await call.getByRole('button', { name: /नया समय/ }).click();
  await expect(page.locator('.info')).toContainText('Voice requested another attempt');
  await page.getByRole('button', { name: 'Take over' }).click();
  await page.getByRole('button', { name: 'Write a reply' }).click();
  const reply = page.getByLabel('Operator reply');
  await reply.fill('Which entrance should the courier use?');
  await reply.press('Enter');
  await expect(customer.locator('.bubble').last()).toContainText('Which entrance');
  await page.getByRole('button', { name: 'Hand back' }).click();
  await expect(page.getByRole('button', { name: 'Take over' })).toBeVisible();
  await customer.getByPlaceholder('Message').fill('STOP');
  await customer.getByRole('button', { name: 'Send message' }).click();
  await expect(customer.getByText('Opted out', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Demo options' }).click();
  await page.getByRole('button', { name: 'Restart demo' }).click();
  await expect(page.locator('.row')).toHaveCount(16);
  await customer.reload();
  await expect(customer.getByRole('alert')).toContainText('expired');
  await other.goto('/operator');
  await expect(other.getByLabel('Operator token')).toBeVisible();
  expect(errors).toEqual([]);
  await second.close();
});

test('repeating Hindi return consent acknowledges the return without an ops case', async ({
  page,
}) => {
  await page.goto('/');
  await create(page, 'Order refused');
  const input = page.getByPlaceholder('Reply as customer…');
  const approval = 'हाँ, वापस भेज दें।';
  const send = async (text: string) => {
    await input.fill(text);
    await input.press('Enter');
    await expect(page.locator('.delivery')).toHaveCount(0);
  };
  await send('वापस भेज दीजिए');
  await expect(page.locator('.info .pending')).toContainText('Awaiting confirmation');
  await send(approval);
  await expect(page.locator('.operation.verified')).toHaveCount(1);
  await send(approval);
  await expect(page.locator('.bubble').last()).toContainText('पहले ही दर्ज');
  await expect(page.locator('.bubble').filter({ hasText: approval })).toHaveCount(2);
  await expect(page.locator('.info')).toContainText('1 TMS call');
  await expect(page.locator('.info')).not.toContainText('Follow-up after confirmed change');
  await send('हाँ, वापस भेज दें?');
  await expect(page.locator('.info')).toContainText('Follow-up after confirmed change');
  await expect(page.locator('.operation.verified')).toHaveCount(1);
});

test('customer can create a private Telegram invite on a new demo', async ({ page, context }) => {
  const bot = process.env.DEMO_ORIGIN ? process.env.DEMO_BOT_USERNAME : 'NdrExampleBot';
  test.skip(!bot, 'Live bot credentials are optional');
  await page.goto('/');
  await create(page, 'Order refused');
  const opened = context.waitForEvent('page');
  await page.getByRole('link', { name: 'Open customer chat' }).click();
  const chat = await opened;
  await chat.setViewportSize({ width: 360, height: 740 });
  await chat.getByRole('button', { name: 'Continue in Telegram' }).click();
  const link = chat.getByRole('link', { name: 'Open Telegram' });
  await expect(link).toHaveAttribute('href', /^https:\/\/t\.me\/\w+\?start=[\w-]{32}$/);
  expect(new URL((await link.getAttribute('href'))!).pathname).toBe('/' + bot);
  await expect(link).toHaveAttribute('rel', 'noreferrer');
  expect(
    await chat.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
  await chat.getByPlaceholder('Message').fill('return it');
  await chat.getByRole('button', { name: 'Send message' }).click();
  await expect(link).toHaveCount(0);
});

test('complaint, operator handback and landmark correction protect the written outcome', async ({
  page,
}) => {
  await page.goto('/');
  const input = page.getByPlaceholder('Reply as customer…');
  const send = async (text: string) => {
    await input.fill(text);
    await input.press('Enter');
    await expect(page.locator('.delivery')).toHaveCount(0);
  };
  const last = page.locator('.bubble').last();
  const writes = page.locator('.operation.verified');
  await create(page, 'Order refused');
  await send('You idiots, I want a human now!');
  await expect(page.locator('.info')).toContainText('Handed to operations');
  await page.getByRole('button', { name: 'Take over' }).click();
  await page.getByRole('button', { name: 'Write a reply' }).click();
  const reply = page.getByLabel('Operator reply');
  await reply.fill('I can help. Would you like this parcel returned?');
  await reply.press('Enter');
  await expect(last).toContainText('parcel returned');
  await page.getByRole('button', { name: 'Hand back' }).click();
  await send('Yes, please.');
  await expect(last).toContainText('return');
  await expect(writes).toHaveCount(0);
  await send('Return it to sender.');
  await expect(page.locator('.info .pending')).toContainText('Awaiting confirmation');
  await send('Yes');
  await expect(writes).toHaveCount(1);
  await create(page, 'Address issue');
  await send('Flat 4, 19 Paper Lane, near the blue clock, PIN 000000');
  await expect(last).toContainText('valid six-digit PIN');
  await send('560001');
  await expect(last).toContainText('blue clock');
  await send('No, the landmark is green tower, not blue clock.');
  await expect(last).toContainText('near green tower, PIN 560001');
  await expect(last).not.toContainText('blue clock');
  await expect(writes).toHaveCount(0);
  await send('yes');
  await expect(writes).toHaveCount(1);
});
