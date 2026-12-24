import { expect, type Page } from '@playwright/test';

import { t } from '@/i18n/t';

import { test } from '../../../browser-tests/test';

const RETURN_PATH = '/sign-in/return';
const SESSION_KEY = 'ninety.session';
const VERIFIER_KEY = 'ninety.sign-in';

const signedIn = (page: Page) => page.getByRole('heading', { name: t('home.heading') });
const continueWithHevy = (page: Page) => page.getByRole('button', { name: t('signIn.continue') });
const storage = (page: Page) => page.evaluate(() => ({ ...sessionStorage, ...localStorage }));

async function goToConsent(page: Page) {
  await page.goto('/');
  await expect(page).toHaveURL('/sign-in');
  await continueWithHevy(page).tap();
  await expect(page.getByRole('link', { name: 'Approve' })).toBeVisible();
}

/** The address the API sent the browser back to, which the app takes out of the address bar. */
async function approve(page: Page): Promise<string> {
  const callback = page.waitForResponse(/\/auth\/hevy\/callback/);
  await page.getByRole('link', { name: 'Approve' }).tap();
  return (await (await callback).headerValue('location')) ?? '';
}

function countSessionRequests(page: Page): () => number {
  let count = 0;
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/v1/session')) count += 1;
  });
  return () => count;
}

async function addressesInHistory(page: Page): Promise<string[]> {
  const devtools = await page.context().newCDPSession(page);
  const { entries } = await devtools.send('Page.getNavigationHistory');
  return entries.map(({ url }) => url);
}

test('approving in Hevy signs in, and a reload keeps the session', async ({ page }) => {
  await goToConsent(page);
  await approve(page);
  await expect(signedIn(page)).toBeVisible();
  await expect(page).toHaveURL('/');
  await expect(page.getByText(t('home.connected'))).toBeVisible();
  await page.reload();
  await expect(page.getByText(t('home.connected'))).toBeVisible();
});

test('declining in Hevy says so, and the person can start again', async ({ page }) => {
  await goToConsent(page);
  await page.getByRole('link', { name: 'Deny' }).tap();
  await expect(page.getByRole('alert')).toHaveText(t('signInReturn.accessDenied'));
  await expect(page).toHaveURL(RETURN_PATH);
  expect(await storage(page)).toEqual({});
  await continueWithHevy(page).tap();
  await approve(page);
  await expect(signedIn(page)).toBeVisible();
});

for (const [slug, message] of [
  ['sign_in_expired', t('signInReturn.expired')],
  ['hevy_unavailable', t('signInReturn.hevyUnavailable')],
  ['sign_in_failed', t('signInReturn.failed')],
  ['made_up', t('signInReturn.failed')],
] as const) {
  test(`returning with ${slug} explains it and offers a new start`, async ({ page }) => {
    await page.goto(`${RETURN_PATH}#error=${slug}`);
    await expect(page.getByRole('alert')).toHaveText(message);
    await expect(continueWithHevy(page)).toBeEnabled();
    await expect(page).toHaveURL(RETURN_PATH);
  });
}

test('a code the API refuses is explained, and is sent once', async ({ page }) => {
  const requests = countSessionRequests(page);
  await goToConsent(page);
  await page.evaluate((key) => sessionStorage.setItem(key, 'v'.repeat(43)), VERIFIER_KEY);
  await approve(page);
  await expect(page.getByRole('alert')).toHaveText(
    'This sign-in can no longer be finished. Start again.',
  );
  await page.reload();
  await expect(page.getByRole('alert')).toHaveText(t('signInReturn.nothing'));
  expect(requests()).toBe(1);
});

test('a return address that is opened again sends nothing', async ({ page }) => {
  const requests = countSessionRequests(page);
  await goToConsent(page);
  const returnAddress = await approve(page);
  await expect(signedIn(page)).toBeVisible();
  expect(returnAddress).toContain(`${RETURN_PATH}#code=`);
  await page.goto(returnAddress);
  await expect(page.getByRole('alert')).toHaveText(t('signInReturn.expired'));
  await expect(page).toHaveURL(RETURN_PATH);
  expect(requests()).toBe(1);
});

test('the return address of a sign-in this browser did not start sends nothing', async ({
  page,
}) => {
  const requests = countSessionRequests(page);
  await page.goto(`${RETURN_PATH}#code=somebody-elses`);
  await expect(page.getByRole('alert')).toHaveText(t('signInReturn.expired'));
  expect(requests()).toBe(0);
});

test('going back after signing in does not finish it a second time', async ({ page }) => {
  const requests = countSessionRequests(page);
  await goToConsent(page);
  await approve(page);
  await expect(signedIn(page)).toBeVisible();
  await page.goBack();
  await expect(page.getByRole('link', { name: 'Approve' })).toBeVisible();
  await page.goForward();
  await expect(signedIn(page)).toBeVisible();
  expect(requests()).toBe(1);
});

test('the return page without a code leads home or to a new start', async ({ page }) => {
  await page.goto(RETURN_PATH);
  await expect(page.getByRole('alert')).toHaveText(t('signInReturn.nothing'));
  await continueWithHevy(page).tap();
  await approve(page);
  await expect(signedIn(page)).toBeVisible();
  await page.goto(RETURN_PATH);
  await expect(signedIn(page)).toBeVisible();
  await expect(page).toHaveURL('/');
});

test('a sign-in that cannot start says why beside the button', async ({ page }) => {
  await page.route('/api/v1/sign-ins', (route) => route.abort());
  await page.goto('/sign-in');
  await continueWithHevy(page).tap();
  await expect(page.getByRole('alert')).toHaveText(t('error.unreachable'));
  await expect(continueWithHevy(page)).toBeEnabled();
});

test('the code is out of the address and of history before it is sent', async ({ page }) => {
  await goToConsent(page);
  let addresses: string[] = [];
  await page.route('/api/v1/session', async (route) => {
    if (addresses.length === 0) addresses = [page.url(), ...(await addressesInHistory(page))];
    await route.continue();
  });
  const code = new URL(await approve(page)).hash.slice('#code='.length);
  await expect(signedIn(page)).toBeVisible();
  expect(code).not.toBe('');
  expect(addresses[0]).toMatch(/\/sign-in\/return$/);
  expect(addresses.join('\n')).not.toContain(code);
});

test('no address, log or other storage key ever holds the code, the verifier or the token', async ({
  page,
}) => {
  const seen: string[] = [];
  page.on('console', (message) => seen.push(message.text()));
  page.on('request', (request) => {
    // The browser keeps a fragment to itself; Playwright shows it on the page it belongs to.
    seen.push(request.url().split('#')[0] ?? '');
  });
  await goToConsent(page);
  const { [VERIFIER_KEY]: verifier = '', ...nothingElse } = await storage(page);
  expect(verifier).toHaveLength(43);
  expect(nothingElse).toEqual({});

  const code = new URL(await approve(page)).hash.slice('#code='.length);
  await expect(page.getByText(t('home.connected'))).toBeVisible();
  const { [SESSION_KEY]: token = '', ...alsoNothing } = await storage(page);
  expect(token).not.toBe('');
  expect(alsoNothing).toEqual({});

  seen.push(...(await addressesInHistory(page)));
  seen.push(await page.evaluate(() => JSON.stringify(history.state) + document.cookie));
  for (const secret of [code, verifier, token]) {
    expect(secret).not.toBe('');
    expect(seen.join('\n')).not.toContain(secret);
  }
});
