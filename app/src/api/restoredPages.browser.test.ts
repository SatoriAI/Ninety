import { expect, type Page } from '@playwright/test';

import { t, type MessageKey } from '@/i18n/t';

import {
  answerFor,
  exchangeCode,
  HOSTED,
  readAssistants,
  storeRequest,
} from '../../browser-tests/assistants';
import { askAsAccount, readSettings, startProgram } from '../../browser-tests/asAccount';
import {
  forgetSession,
  goBackTo,
  isStillThePage,
  markPage,
  test,
} from '../../browser-tests/keeping';
import { signIn, token } from '../../browser-tests/signIn';

/** A page out of the browser's cache, in a tab that holds another session by now. */

const button = (page: Page, key: MessageKey) =>
  page.getByRole('button', { name: t(key), exact: true });

async function stateOf(page: Page, bearer: string | null) {
  const headers = { Authorization: `Bearer ${bearer}` };
  return (await page.request.get('/api/v1/session', { headers })).status();
}

async function endAtTheServer(page: Page, bearer: string | null) {
  const headers = { Authorization: `Bearer ${bearer}` };
  expect((await page.request.delete('/api/v1/session', { headers })).status()).toBe(204);
}

for (const isAlive of [true, false]) {
  const how = isAlive ? 'is still alive' : 'has ended';
  for (const path of ['/', '/settings', '/changes'] as const) {
    test(`${path} of an account whose session ${how} comes back as the account of the tab`, async ({
      keeping: page,
    }) => {
      const user = `${isAlive ? 'alive' : 'ended'}-${path.replace('/', '')}`;
      await signIn(page, `kept-${user}`);
      await startProgram(page);
      const older = await token(page);
      await page.goto(path);
      const shown = {
        '/': page.getByText('Squat: in Hevy'),
        '/settings': button(page, 'paused.turnOn'),
        '/changes': page.getByRole('link', { name: /^New program/ }),
      }[path];
      await expect(shown).toBeVisible();
      const marked = await markPage(page);
      await page.goto('/status');
      await forgetSession(page);
      if (!isAlive) await endAtTheServer(page, older);
      await signIn(page, `present-${user}`);
      const present = await token(page);
      const asOlder: string[] = [];
      page.on('request', (request) => {
        if (request.headers().authorization === `Bearer ${older}`) asOlder.push(request.url());
      });
      await goBackTo(page, marked);
      await expect.poll(() => isStillThePage(page)).toBe(false);
      // Nothing of the older account was painted, asked for or left.
      expect(await page.evaluate(() => sessionStorage.getItem('woken'))).toBe('0');
      await expect(page).toHaveURL(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      if (path === '/settings') {
        await button(page, 'paused.turnOn').tap();
        await expect(page.getByText(t('paused.on'))).toBeVisible();
        expect(await readSettings(page)).toMatchObject({ paused: true });
      } else await expect(shown).toHaveCount(0);
      expect(asOlder).toEqual([]);
      expect(await token(page)).toBe(present);
      expect(await stateOf(page, present)).toBe(200);
      expect(await stateOf(page, older)).toBe(isAlive ? 200 : 401);
    });
  }
}

test('an assistant is given access to the account of the tab, and not to the one before', async ({
  keeping: page,
}) => {
  const opened = await answerFor(page, HOSTED);
  await signIn(page, 'was-asked-before');
  const older = await token(page);
  const request = await storeRequest(page);
  await page.goto(`/connect#request=${request}`);
  await button(page, 'connect.approve').tap();
  await expect(button(page, 'connect.confirm')).toBeEnabled();
  const marked = await markPage(page);
  await page.goto('/status');
  await forgetSession(page);
  await signIn(page, 'is-asked-now');
  await page.evaluate((kept) => sessionStorage.setItem('ninety.connect', kept), request);
  await goBackTo(page, marked);
  await expect.poll(() => isStillThePage(page)).toBe(false);
  await expect(button(page, 'connect.approve')).toBeEnabled();
  await expect(button(page, 'connect.confirm')).toHaveCount(0);
  await button(page, 'connect.approve').tap();
  await button(page, 'connect.confirm').tap();
  await expect(page.getByText('Back at the assistant')).toBeVisible();
  await exchangeCode(page, new URL(opened[0] ?? '').searchParams.get('code') ?? '', HOSTED);
  await page.goto('/');
  expect(await readAssistants(page)).toHaveLength(1);
  const headers = { Authorization: `Bearer ${older}` };
  const before = await page.request.get('/api/v1/assistants', { headers });
  expect(await before.json()).toMatchObject({ items: [] });
});

for (const [how, delay] of [
  ['never', null],
  ['late', 40],
] as const) {
  test(`a page that is ${how} told that it is visible is loaded anew all the same`, async ({
    keeping: page,
  }) => {
    await page.addInitScript((wait) => {
      let isOurs = false;
      const holdBack = (event: Event) => {
        if (isOurs) return;
        event.stopImmediatePropagation();
        if (wait === null) return;
        setTimeout(() => {
          isOurs = true;
          document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
          isOurs = false;
        }, wait);
      };
      window.addEventListener('visibilitychange', holdBack, true);
    }, delay);
    await signIn(page, `is-${how}-told`);
    await page.goto('/settings');
    await expect(button(page, 'paused.turnOn')).toBeVisible();
    const older = await token(page);
    const marked = await markPage(page);
    await page.goto('/status');
    await goBackTo(page, marked);
    // With the same session it is shown as it was left.
    expect(await isStillThePage(page)).toBe(true);
    const opacity = () => page.evaluate(() => getComputedStyle(document.documentElement).opacity);
    expect(await opacity()).toBe('1');
    await page.goto('/status');
    await forgetSession(page);
    await signIn(page, `is-${how}-told-later`);
    const asOlder: string[] = [];
    page.on('request', (request) => {
      if (request.headers().authorization === `Bearer ${older}`) asOlder.push(request.url());
    });
    await page.evaluate(() => sessionStorage.removeItem('woken'));
    await goBackTo(page, marked);
    await expect.poll(() => isStillThePage(page)).toBe(false);
    await expect(button(page, 'paused.turnOn')).toBeEnabled();
    expect(asOlder).toEqual([]);
  });
}

test('while the page is loaded anew, a press on what stood there does nothing', async ({
  keeping: page,
}) => {
  await signIn(page, 'presses-before-it-loads');
  await page.goto('/settings');
  const pause = button(page, 'paused.turnOn');
  await pause.scrollIntoViewIfNeeded();
  const box = await pause.boundingBox();
  await pause.evaluate((element) => {
    element.addEventListener('pointerdown', () => sessionStorage.setItem('pressed', 'yes'));
  });
  if (!box) throw new Error('There is nothing to press.');
  const marked = await markPage(page);
  await page.goto('/status');
  await forgetSession(page);
  await signIn(page, 'is-not-touched');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const { promise: isLoading, resolve: begin } = Promise.withResolvers<void>();
  await page.route('**/settings', async (route) => {
    if (route.request().resourceType() !== 'document') return route.continue();
    begin();
    await held;
    return route.continue();
  });
  // Nothing can be asked of the page now until it is loaded, only pressed.
  const isBack = goBackTo(page, marked);
  await isLoading;
  // Longer than a press is taken for the rest of another.
  await page.waitForTimeout(600);
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  release();
  await isBack;
  expect(await page.evaluate(() => sessionStorage.getItem('pressed'))).toBeNull();
  await expect.poll(() => isStillThePage(page)).toBe(false);
  await expect(pause).toBeEnabled();
});

test('after signing out, a page that was kept shows nothing and leads to signing in', async ({
  keeping: page,
}) => {
  await signIn(page, 'signs-out-and-goes-back');
  await startProgram(page);
  await page.goto('/changes');
  await expect(page.getByRole('link', { name: /^New program/ })).toBeVisible();
  const marked = await markPage(page);
  await page.goto('/status');
  await endAtTheServer(page, await token(page));
  await forgetSession(page);
  await goBackTo(page, marked);
  await expect(page).toHaveURL('/sign-in');
  expect(await page.evaluate(() => sessionStorage.getItem('woken'))).toBe('0');
  await expect(page.getByRole('link', { name: /^New program/ })).toHaveCount(0);
});

test('the same account, signed in again, goes on with its new session', async ({
  keeping: page,
}) => {
  await signIn(page, 'signs-in-again');
  await page.goto('/settings');
  await expect(button(page, 'paused.turnOn')).toBeVisible();
  const marked = await markPage(page);
  await page.goto('/status');
  await endAtTheServer(page, await token(page));
  await forgetSession(page);
  await signIn(page, 'signs-in-again');
  const present = await token(page);
  await goBackTo(page, marked);
  await expect.poll(() => isStillThePage(page)).toBe(false);
  await button(page, 'paused.turnOn').tap();
  await expect(page.getByText(t('paused.on'))).toBeVisible();
  expect(await token(page)).toBe(present);
  expect((await askAsAccount(page, 'GET', '/session')).status()).toBe(200);
});

test('with the same session a page that was kept is shown as it was left', async ({
  keeping: page,
}) => {
  await signIn(page, 'only-goes-back');
  await page.goto('/settings');
  await button(page, 'automatic.turnOn').tap();
  await expect(button(page, 'automatic.keep')).toBeVisible();
  const marked = await markPage(page);
  await page.goto('/status');
  await goBackTo(page, marked);
  expect(await isStillThePage(page)).toBe(true);
  await expect(button(page, 'automatic.keep')).toBeVisible();
  const { opacity, visibility } = await page.evaluate(() => {
    const seen = getComputedStyle(document.documentElement);
    return { opacity: seen.opacity, visibility: seen.visibility };
  });
  expect([opacity, visibility]).toEqual(['1', 'visible']);
});
