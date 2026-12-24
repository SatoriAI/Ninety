import { expect, type Page } from '@playwright/test';

import { t } from '@/i18n/t';

import { test } from '../../../browser-tests/test';

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const token = (page: Page) => page.evaluate(() => sessionStorage.getItem('ninety.session'));

/** A session of its own for each page; `user` is whom the stand-in for Hevy says it is. */
async function signIn(page: Page, user: string) {
  await page.bringToFront();
  await page.goto('/sign-in');
  await button(page, t('signIn.continue')).tap();
  const approve = page.getByRole('link', { name: 'Approve' });
  const address = await approve.getAttribute('href');
  await page.goto(`${address}&user=${user}`);
  await expect(page.getByText(t('home.connected'))).toBeVisible();
}

async function statusOf(page: Page, bearer: string | null): Promise<number> {
  const headers = { Authorization: `Bearer ${bearer}` };
  return (await page.request.get('/api/v1/session', { headers })).status();
}

async function expectSignedOut(page: Page) {
  await expect(page).toHaveURL('/sign-in');
  expect(await token(page)).toBeNull();
  await page.goto('/');
  await expect(page).toHaveURL('/sign-in');
}

test('signing out ends this session and no other', async ({ page, context }) => {
  const other = await context.newPage();
  await signIn(page, 'signs-out');
  await signIn(other, 'signs-out');
  // A tab in the background is slow to be tapped.
  await page.bringToFront();
  const ended = await token(page);
  await button(page, t('home.signOut')).tap();
  await expectSignedOut(page);
  expect(await statusOf(page, ended)).toBe(401);
  await other.reload();
  await expect(other.getByText(t('home.connected'))).toBeVisible();
});

test('signing out everywhere asks again, then ends every session', async ({ page, context }) => {
  const other = await context.newPage();
  await signIn(page, 'signs-out-everywhere');
  await signIn(other, 'signs-out-everywhere');
  await page.bringToFront();
  await button(page, t('home.signOutEverywhere')).tap();
  await button(page, t('home.staySignedIn')).tap();
  expect(await statusOf(page, await token(page))).toBe(200);

  await button(page, t('home.signOutEverywhere')).tap();
  await button(page, t('home.signOutEverywhereConfirm')).tap();
  await expectSignedOut(page);
  // The other tab still holds its token. The first 401 ends the session there as well.
  expect(await token(other)).not.toBeNull();
  await other.reload();
  await expectSignedOut(other);
});

test('a 401 to any call ends the session in the app', async ({ page }) => {
  await signIn(page, 'ended-elsewhere');
  const headers = { Authorization: `Bearer ${await token(page)}` };
  expect((await page.request.delete('/api/v1/session', { headers })).status()).toBe(204);
  await button(page, t('home.signOut')).tap();
  await expectSignedOut(page);
});

test('signing out without a connection fails and says so', async ({ page }) => {
  await signIn(page, 'offline');
  await page.route('/api/v1/session', (route) => route.abort());
  await button(page, t('home.signOut')).tap();
  await expect(page.getByRole('alert')).toHaveText(t('error.unreachable'));
  expect(await token(page)).not.toBeNull();
});

test('a lost Hevy connection shows the day of deletion and a way to connect again', async ({
  page,
}) => {
  await signIn(page, 'lost');
  await page.route('/api/v1/session', (route) =>
    route.fulfill({
      json: {
        expires_at: '2027-01-20T12:00:00Z',
        hevy: 'reconnect_required',
        deletion_at: '2027-01-23T12:00:00Z',
        program: null,
      },
    }),
  );
  await page.reload();
  await expect(page.getByText(t('home.reconnect'))).toBeVisible();
  await expect(page.getByText(t('home.deletion', { date: '23 January 2027' }))).toBeVisible();
  await expect(button(page, t('signIn.continue'))).toBeEnabled();
});
