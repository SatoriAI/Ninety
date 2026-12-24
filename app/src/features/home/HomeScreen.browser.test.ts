import { expect, type Page, type Route } from '@playwright/test';

import { SIGN_OUT_TIMEOUT_MS } from '@/api/deleteSession';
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

/** Answers the request that ends sessions at `path`; every other request still reaches the API. */
async function answerDelete(page: Page, path: string, answer: (route: Route) => unknown) {
  await page.route(path, async (route) => {
    await (route.request().method() === 'DELETE' ? answer(route) : route.continue());
  });
}

const failures = [
  ['no connection', (route: Route) => route.abort(), t('error.unreachable')],
  ['a server error', (route: Route) => route.fulfill({ status: 500 }), t('error.unexpected')],
  ['no answer at all', () => {}, t('error.unreachable')],
] as const;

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

test('signing out of a session that has already ended works as well', async ({ page }) => {
  await signIn(page, 'ended-elsewhere');
  const headers = { Authorization: `Bearer ${await token(page)}` };
  expect((await page.request.delete('/api/v1/session', { headers })).status()).toBe(204);
  await button(page, t('home.signOut')).tap();
  await expectSignedOut(page);
});

for (const [failure, answer, reason] of failures) {
  test(`signing out ends the session in the app with ${failure}`, async ({ page }) => {
    await signIn(page, 'signs-out-alone');
    await answerDelete(page, '/api/v1/session', answer);
    await button(page, t('home.signOut')).tap();
    await expectSignedOut(page);
  });

  test(`signing out everywhere with ${failure} says so and can be tried again`, async ({
    page,
  }) => {
    await signIn(page, `tries-again-after-${failure.replaceAll(' ', '-')}`);
    await answerDelete(page, '/api/v1/sessions', answer);
    await button(page, t('home.signOutEverywhere')).tap();
    await button(page, t('home.signOutEverywhereConfirm')).tap();
    await expect(page.getByRole('alert')).toHaveText(t('home.signOutEverywhereFailed', { reason }));
    expect(await statusOf(page, await token(page))).toBe(200);
    await page.unroute('/api/v1/sessions');
    await button(page, t('home.signOutEverywhereConfirm')).tap();
    await expectSignedOut(page);
  });
}

test('signing out everywhere that the server answers too late still signs out here', async ({
  page,
}) => {
  await signIn(page, 'answered-late');
  const shown: string[] = [];
  await page.exposeFunction('shown', (sentence: string) => void shown.push(sentence));
  await page.evaluate(() => {
    new MutationObserver(() => {
      const alert = document.querySelector('[role="alert"]');
      if (alert)
        (window as unknown as { shown(text: string | null): void }).shown(alert.textContent);
    }).observe(document.body, { childList: true, subtree: true });
  });
  await answerDelete(page, '/api/v1/sessions', async (route) => {
    // Every session has ended, and the app hears of it only after it has stopped waiting.
    const answer = await route.fetch();
    await new Promise((resolve) => setTimeout(resolve, SIGN_OUT_TIMEOUT_MS + 1_000));
    await route.fulfill({ response: answer }).catch(() => {});
  });
  await button(page, t('home.signOutEverywhere')).tap();
  await button(page, t('home.signOutEverywhereConfirm')).tap();
  await expectSignedOut(page);
  expect(shown).toEqual([]);
});

for (const [failure, answer, reason] of failures.slice(0, 2)) {
  test(`signing out everywhere does not say who is signed in when every call has ${failure}`, async ({
    page,
  }) => {
    await signIn(page, 'cannot-check');
    await page.route('/api/v1/session*', (route) => void answer(route));
    await button(page, t('home.signOutEverywhere')).tap();
    await button(page, t('home.signOutEverywhereConfirm')).tap();
    const alert = page.getByRole('alert');
    await expect(alert).toHaveText(t('home.signOutEverywhereUnknown', { reason }));
    await expect(button(page, t('home.signOutEverywhereConfirm'))).toBeEnabled();
  });
}

test('a 401 to any call ends the session in the app', async ({ page }) => {
  await signIn(page, 'ended-before');
  const headers = { Authorization: `Bearer ${await token(page)}` };
  expect((await page.request.delete('/api/v1/session', { headers })).status()).toBe(204);
  await button(page, t('home.signOutEverywhere')).tap();
  await button(page, t('home.signOutEverywhereConfirm')).tap();
  await expectSignedOut(page);
});

for (const [path, labels] of [
  ['/api/v1/session', [t('home.signOut')]],
  ['/api/v1/sessions', [t('home.signOutEverywhere'), t('home.signOutEverywhereConfirm')]],
] as const) {
  test(`while ${path} is being ended, no button asks again`, async ({ page }) => {
    await signIn(page, 'taps-twice');
    const asked: string[] = [];
    // The app gives up on an answer after a while. Until then this test holds it back.
    await page.route('/api/v1/session*', (route) => void asked.push(route.request().url()));
    for (const label of labels) await button(page, label).tap();
    const signOut = button(page, t('home.signOut'));
    const everywhere = button(page, labels[1] ?? t('home.signOutEverywhere'));
    await expect(signOut).toBeDisabled();
    await expect(everywhere).toBeDisabled();
    await signOut.tap({ force: true });
    await everywhere.tap({ force: true });
    expect(asked).toEqual([expect.stringMatching(new RegExp(`${path}$`))]);
  });
}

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
