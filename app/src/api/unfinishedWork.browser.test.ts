import { expect, type Page, type Request } from '@playwright/test';

import type { components } from '@/api/schema';
import { t, type MessageKey } from '@/i18n/t';

import { proposeSamples, readSettings, startProgram, train } from '../../browser-tests/asAccount';
import { HOSTED, storeRequest } from '../../browser-tests/assistants';
import {
  forgetSession,
  goBackTo,
  isStillThePage,
  markPage,
  test,
} from '../../browser-tests/keeping';
import { signIn, token } from '../../browser-tests/signIn';

type Schemas = components['schemas'];

/** What a page was waiting for when it went to sleep, in a tab that is somebody else's by now. */

const button = (page: Page, key: MessageKey) =>
  page.getByRole('button', { name: t(key), exact: true });

async function askAs(page: Page, bearer: string | null, path: string) {
  const headers = { Authorization: `Bearer ${bearer}` };
  return page.request.get(`/api/v1${path}`, { headers });
}

type Matches = (request: Request) => boolean;
const asks =
  (method: string, path: string): Matches =>
  (request) =>
    request.method() === method && new URL(request.url()).pathname === `/api/v1${path}`;

/** Has the API answer the next such request, and keeps the answer from the page until `release`. */
async function holdAnswer(page: Page, matches: Matches) {
  const { promise: isAsked, resolve: asked } = Promise.withResolvers<void>();
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  let isHeld = false;
  await page.route('**/api/v1/**', async (route) => {
    if (isHeld || !matches(route.request())) return route.fallback();
    isHeld = true;
    const response = await route.fetch();
    asked();
    await held;
    // The page can be gone by now.
    await route.fulfill({ response }).catch(() => {});
  });
  return { isAsked, release };
}

/**
 * Leaves the page as it is, has somebody else sign in, and goes back. Lists what is sent with the
 * older session from the moment it wakes. Loading the page anew takes a while, as on a phone, so
 * that whatever goes on in the old one has the time to.
 */
async function wakeAsAnother(page: Page, name: string, release: () => void) {
  const older = await token(page);
  const { pathname } = new URL(page.url());
  const marked = await markPage(page);
  await page.goto('/status');
  await forgetSession(page);
  await signIn(page, `takes-over-${name}`);
  const present = await token(page);
  const sent: string[] = [];
  page.on('request', (request) => {
    if (request.headers().authorization !== `Bearer ${older}`) return;
    sent.push(`${request.method()} ${new URL(request.url()).pathname}`);
  });
  await page.route(`**${pathname}`, async (route) => {
    if (route.request().resourceType() !== 'document') return route.fallback();
    await new Promise((resolve) => setTimeout(resolve, 1_500));
    return route.continue();
  });
  release();
  await goBackTo(page, marked);
  await expect.poll(() => isStillThePage(page)).toBe(false);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  expect(await token(page)).toBe(present);
  return { older, sent };
}

test('a switch whose settings were still being read is not turned', async ({ keeping: page }) => {
  await signIn(page, 'turns-a-switch-and-leaves');
  await page.goto('/settings');
  await button(page, 'automatic.turnOn').tap();
  await expect(button(page, 'automatic.confirm')).toBeEnabled();
  const { isAsked, release } = await holdAnswer(page, asks('GET', '/settings'));
  await button(page, 'automatic.confirm').tap();
  await isAsked;
  const { older, sent } = await wakeAsAnother(page, 'the-switch', release);
  expect(sent).toEqual([]);
  expect(await (await askAs(page, older, '/settings')).json()).toMatchObject({ automatic: false });
  expect(await readSettings(page)).toMatchObject({ automatic: false });
});

test('a proposal that was still being read once more is not accepted', async ({
  keeping: page,
}) => {
  await signIn(page, 'accepts-and-leaves');
  const { id } = await proposeSamples(page);
  await page.goto(`/proposals/${id}`);
  await button(page, 'accept.accept').tap();
  await expect(button(page, 'accept.confirm')).toBeEnabled();
  const { isAsked, release } = await holdAnswer(page, asks('GET', `/proposals/${id}`));
  await button(page, 'accept.confirm').tap();
  await isAsked;
  const { older, sent } = await wakeAsAnother(page, 'the-proposal', release);
  expect(sent).toEqual([]);
  const proposal: Schemas['Proposal'] = await (await askAs(page, older, `/proposals/${id}`)).json();
  expect(proposal.status).toBe('pending');
});

test('a workout is not judged again after the settings were read', async ({ keeping: page }) => {
  await signIn(page, 'recalculates-and-leaves');
  await startProgram(page);
  const held = await train(page, { lift: 'Squat', logged: 'one_set' });
  await page.goto(`/workouts/${held.id}`);
  await expect(button(page, 'recalculate.act')).toBeEnabled();
  const { isAsked, release } = await holdAnswer(page, asks('GET', '/settings'));
  await page.waitForTimeout(500);
  await button(page, 'recalculate.act').tap();
  await isAsked;
  const { older, sent } = await wakeAsAnother(page, 'the-workout', release);
  expect(sent).toEqual([]);
  expect(await (await askAs(page, older, `/workouts/${held.id}`)).json()).toEqual(held);
});

test('a workout is not simulated after the settings were read', async ({ keeping: page }) => {
  await signIn(page, 'simulates-and-leaves');
  await startProgram(page);
  await page.goto('/workouts');
  await expect(button(page, 'simulate.act')).toBeEnabled();
  const { isAsked, release } = await holdAnswer(page, asks('GET', '/settings'));
  await page.waitForTimeout(500);
  await button(page, 'simulate.act').tap();
  await isAsked;
  const { older, sent } = await wakeAsAnother(page, 'the-simulation', release);
  expect(sent).toEqual([]);
  expect(await (await askAs(page, older, '/workouts')).json()).toMatchObject({ items: [] });
});

test('a read that waits for its next try is not tried again', async ({ keeping: page }) => {
  await signIn(page, 'waits-for-another-try');
  let tries = 0;
  await page.route('**/api/v1/changes*', (route) => {
    tries += 1;
    return route.fulfill({ status: 500, json: {} });
  });
  await page.goto('/changes');
  await expect.poll(() => tries).toBe(2);
  const { sent } = await wakeAsAnother(page, 'the-try', () => {});
  expect(sent).toEqual([]);
});

test('an approval that is answered after somebody else signed in is not followed', async ({
  keeping: page,
}) => {
  const opened: string[] = [];
  await page.route('https://callback.test/**', (route) => {
    opened.push(route.request().url());
    return route.fulfill({ status: 204 });
  });
  await signIn(page, 'approves-and-leaves');
  await page.goto(`/connect#request=${await storeRequest(page, HOSTED)}`);
  await button(page, 'connect.approve').tap();
  const { isAsked, release } = await holdAnswer(page, asks('POST', '/assistant-requests/decision'));
  await button(page, 'connect.confirm').tap();
  await isAsked;
  const { sent } = await wakeAsAnother(page, 'the-approval', release);
  expect(sent).toEqual([]);
  expect(opened).toEqual([]);
});

test('a sign-out that is answered late leaves the numbers that the next person typed', async ({
  keeping: page,
}) => {
  await signIn(page, 'signs-out-and-leaves');
  await page.goto('/access');
  await expect(button(page, 'home.signOut')).toBeEnabled();
  const { isAsked, release } = await holdAnswer(page, asks('DELETE', '/session'));
  await button(page, 'home.signOut').tap();
  await isAsked;
  await page.evaluate(() => {
    // Of the page that sleeps, and noted in the tab. What it is about is typed right before.
    window.addEventListener(
      'pageshow',
      () => sessionStorage.setItem('ninety.draft', 'typed'),
      true,
    );
    const remove = sessionStorage.removeItem.bind(sessionStorage);
    Storage.prototype.removeItem = (key) => {
      if (key === 'ninety.draft') sessionStorage.setItem('was-forgotten', 'yes');
      remove(key);
    };
  });
  const { sent } = await wakeAsAnother(page, 'the-numbers', release);
  expect(sent).toEqual([]);
  expect(await page.evaluate(() => sessionStorage.getItem('was-forgotten'))).toBeNull();
});

test('a sign-in that somebody began and left does not send the next person to Hevy', async ({
  keeping: page,
}) => {
  await page.goto('/sign-in');
  const { isAsked, release } = await holdAnswer(page, asks('POST', '/sign-ins'));
  await button(page, 'signIn.continue').tap();
  await isAsked;
  const marked = await markPage(page);
  await page.goto('/status');
  await signIn(page, 'does-not-sign-in-twice');
  const opened: string[] = [];
  page.on('request', (request) => {
    if (request.isNavigationRequest()) opened.push(new URL(request.url()).pathname);
  });
  release();
  await goBackTo(page, marked);
  await expect(page).toHaveURL('/');
  await expect(page.getByText(t('home.connected'))).toBeVisible();
  // Loaded anew, once or more often, and never sent elsewhere.
  expect(new Set(opened)).toEqual(new Set(['/sign-in']));
  expect(await page.evaluate(() => sessionStorage.getItem('ninety.sign-in'))).toBeNull();
});

/** Opens the page that finishes a sign-in, whose answer is held, and leaves it. */
async function leaveWhileFinishing(page: Page, user: string) {
  let issued = '';
  const { promise: isAsked, resolve: asked } = Promise.withResolvers<void>();
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route('**/api/v1/session', async (route) => {
    if (issued !== '' || route.request().method() !== 'POST') return route.fallback();
    const response = await route.fetch();
    issued = (await response.json()).token;
    asked();
    await held;
    await route.fulfill({ response }).catch(() => {});
  });
  await page.goto('/sign-in');
  await button(page, 'signIn.continue').tap();
  const address = await page.getByRole('link', { name: 'Approve' }).getAttribute('href');
  await page.goto(`${address}&user=${user}`);
  await isAsked;
  const marked = await markPage(page);
  await page.goto('/status');
  return { issued, release, marked };
}

test('a sign-in that is answered after somebody else signed in does not take their place', async ({
  keeping: page,
}) => {
  const { issued, release, marked } = await leaveWhileFinishing(page, 'is-answered-too-late');
  await signIn(page, 'signed-in-meanwhile');
  const present = await token(page);
  await page.route('**/sign-in/return', async (route) => {
    if (route.request().resourceType() !== 'document') return route.fallback();
    await new Promise((resolve) => setTimeout(resolve, 1_500));
    return route.continue();
  });
  release();
  await goBackTo(page, marked);
  await expect(page.getByText(t('home.connected'))).toBeVisible();
  expect(await token(page)).toBe(present);
  expect((await askAs(page, present, '/session')).status()).toBe(200);
  // Nobody holds it, so it is ended.
  await expect.poll(async () => (await askAs(page, issued, '/session')).status()).toBe(401);
});

test('a sign-in that is answered after another one was over does not sign in', async ({
  keeping: page,
}) => {
  const { issued, release, marked } = await leaveWhileFinishing(page, 'is-answered-much-later');
  await signIn(page, 'came-and-went');
  await page.goto('/access');
  await button(page, 'home.signOut').tap();
  await expect(page).toHaveURL('/sign-in');
  release();
  await goBackTo(page, marked);
  await expect(page.getByRole('alert')).toHaveText(t('signInReturn.expired'));
  expect(await token(page)).toBeNull();
  await expect.poll(async () => (await askAs(page, issued, '/session')).status()).toBe(401);
});
