import { expect, type Locator, type Page, type Route } from '@playwright/test';

import type { components } from '@/api/schema';
import { t, type MessageKey } from '@/i18n/t';

import {
  acceptSkip,
  askAsAccount,
  proposeSkip,
  readChange,
  readSettings,
  setDirectly,
  startProgram,
} from '../../../browser-tests/asAccount';
import { signIn, token } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

type Schemas = components['schemas'];

const SETTINGS = '/api/v1/settings';
const ACCOUNT = '/api/v1/account';
const OFF = { automatic: false, mcp_writes: false, paused: false };

const button = (page: Page, key: MessageKey) =>
  page.getByRole('button', { name: t(key), exact: true });
const group = (page: Page, name: keyof typeof OFF) =>
  page.getByRole('group', { name: t(`${name}.heading`), exact: true });

const top = async (element: Locator) => (await element.boundingBox())?.y ?? NaN;

async function open(page: Page, user: string) {
  await signIn(page, user);
  await page.getByRole('link', { name: t('home.settingsLink') }).tap();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(t('settings.heading'));
  await expect(button(page, 'paused.turnOn')).toBeEnabled();
  // A press right after the one that led here would be taken for the rest of it.
  await page.waitForTimeout(500);
}

/** Answers what changes the settings, and leaves reading them alone. Counts the changes. */
async function answerPut(page: Page, answer: (route: Route) => unknown) {
  const sent: unknown[] = [];
  await page.route(SETTINGS, async (route) => {
    if (route.request().method() !== 'PUT') return route.fallback();
    sent.push(route.request().postDataJSON());
    await answer(route);
  });
  return sent;
}

/** What the person agrees to, each sentence of it. */
const SAID = {
  automatic: [
    'automatic.does',
    'automatic.missed',
    'automatic.held',
    'automatic.log',
    'automatic.asks',
    'automatic.assistants',
    'automatic.left',
    'automatic.starts',
    'automatic.creates',
    'automatic.stops',
  ],
  mcp_writes: [
    'mcp_writes.does',
    'mcp_writes.first',
    'mcp_writes.without',
    'mcp_writes.never',
    'mcp_writes.stops',
  ],
  paused: ['paused.does', 'paused.later', 'paused.goesOn'],
  delete: [
    'delete.what',
    'delete.routines',
    'delete.writing',
    'delete.access',
    'delete.new',
    'delete.log',
    'delete.privacyLink',
  ],
} as const;

test('every sentence about a switch and about deleting stands above its button', async ({
  page,
}) => {
  await open(page, 'reads-before-deciding');
  const main = page.getByRole('main');
  for (const [decides, keys, where] of [
    ['automatic.turnOn', SAID.automatic, group(page, 'automatic')],
    ['mcp_writes.turnOn', SAID.mcp_writes, group(page, 'mcp_writes')],
    ['mcp_writes.turnOn', ['mcp_writes.today', 'settings.assistantsLink'], main],
    ['paused.turnOn', SAID.paused, group(page, 'paused')],
    ['delete.delete', SAID.delete, main],
  ] as const) {
    const act = await top(button(page, decides));
    for (const key of keys) {
      const sentence = where.getByText(t(key), { exact: true });
      await expect(sentence).toBeVisible();
      expect(await top(sentence)).toBeLessThan(act);
    }
  }
});

test('the way from deleting to what the log keeps is one link', async ({ page }) => {
  await open(page, 'asks-about-the-log');
  await page.getByRole('link', { name: t('delete.privacyLink') }).tap();
  await expect(page).toHaveURL('/privacy');
  await expect(page.getByText(t('privacy.stored.logs'))).toBeVisible();
});

for (const name of ['automatic', 'mcp_writes'] as const) {
  test(`${name} takes two steps to turn on and one to turn off`, async ({ page }) => {
    await open(page, `switches-${name}`);
    await expect(group(page, name)).toContainText(t(`${name}.off`));
    const sent = await answerPut(page, (route) => route.continue());
    await button(page, `${name}.turnOn`).tap();
    await button(page, `${name}.keep`).tap();
    await button(page, `${name}.turnOn`).tap();
    expect(sent).toEqual([]);
    await button(page, `${name}.confirm`).tap();
    await expect(group(page, name)).toContainText(t(`${name}.on`));
    await expect(group(page, name)).toBeFocused();
    expect(await readSettings(page)).toEqual({ ...OFF, [name]: true });
    await page.reload();
    await expect(group(page, name)).toContainText(t(`${name}.on`));
    await button(page, `${name}.turnOff`).tap();
    await expect(group(page, name)).toContainText(t(`${name}.off`));
    await expect(group(page, name)).toBeFocused();
    expect(await readSettings(page)).toEqual(OFF);
    expect(sent).toHaveLength(2);
  });
}

test('deleting is offered once the switches above it stand, or cannot be read', async ({
  page,
}) => {
  await signIn(page, 'reads-settings-late');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route(SETTINGS, async (route) => {
    await held;
    await route.fallback();
  });
  await page.goto('/settings');
  await expect(page.getByText(t('settings.loading'))).toBeVisible();
  await page.waitForTimeout(300);
  await expect(button(page, 'delete.delete')).toHaveCount(0);
  release();
  await expect(button(page, 'paused.turnOn')).toBeVisible();
  await expect(button(page, 'delete.delete')).toBeEnabled();
  await page.route(SETTINGS, (route) =>
    route.fulfill({ status: 429, json: { detail: 'Later.', codes: ['rate_limited'], fields: {} } }),
  );
  await page.reload();
  await expect(page.getByRole('alert')).toHaveText('Later.');
  await expect(button(page, 'delete.delete')).toBeEnabled();
  // Read later, the switches come below, and what was pressed for them stays where it is.
  const readAgain = button(page, 'settings.readAgain');
  const places = async () => [
    await button(page, 'delete.delete').boundingBox(),
    await readAgain.boundingBox(),
  ];
  const stood = await places();
  await page.unroute(SETTINGS);
  // Without moving the page, which a tap could scroll.
  await readAgain.evaluate((element: HTMLElement) => element.click());
  await expect(button(page, 'automatic.turnOn')).toBeVisible();
  expect(await places()).toEqual(stood);
});

test('pausing and going on take one step each', async ({ page }) => {
  await open(page, 'takes-a-break');
  await button(page, 'paused.turnOn').tap();
  await expect(group(page, 'paused')).toContainText(t('paused.on'));
  await expect(group(page, 'paused')).toBeFocused();
  expect(await readSettings(page)).toEqual({ ...OFF, paused: true });
  await page.waitForTimeout(500);
  await button(page, 'paused.turnOff').tap();
  await expect(group(page, 'paused')).toContainText(t('paused.off'));
  expect(await readSettings(page)).toEqual(OFF);
});

test('the second half of a double press does not turn the pause off again', async ({ page }) => {
  await page.clock.install();
  await open(page, 'pauses-twice');
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
  const sent = await answerPut(page, (route) => route.continue());
  await button(page, 'paused.turnOn').scrollIntoViewIfNeeded();
  const box = await button(page, 'paused.turnOn').boundingBox();
  if (!box) throw new Error('There is nothing to press.');
  const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
  await page.touchscreen.tap(x, y);
  for (let step = 0; step < 40 && !(await button(page, 'paused.turnOff').isVisible()); step += 1) {
    await page.waitForTimeout(100);
    await page.clock.runFor(10);
  }
  await expect(button(page, 'paused.turnOff')).toBeEnabled();
  await page.touchscreen.tap(x, y);
  await expect(page.getByText(t('settings.ignored'))).toBeVisible();
  expect(sent).toHaveLength(1);
});

test('a switch that was changed elsewhere is not put back', async ({ page }) => {
  await open(page, 'has-two-tabs');
  await setDirectly(page, { mcp_writes: true });
  await expect(group(page, 'mcp_writes')).toContainText(t('mcp_writes.off'));
  await button(page, 'paused.turnOn').tap();
  await expect(group(page, 'paused')).toContainText(t('paused.on'));
  await expect(group(page, 'mcp_writes')).toContainText(t('mcp_writes.on'));
  expect(await readSettings(page)).toEqual({ ...OFF, mcp_writes: true, paused: true });
});

test('a switch that is already as it was asked to be sends nothing', async ({ page }) => {
  await open(page, 'was-faster-elsewhere');
  await setDirectly(page, { paused: true });
  const sent = await answerPut(page, (route) => route.continue());
  await button(page, 'paused.turnOn').tap();
  await expect(group(page, 'paused')).toContainText(t('paused.on'));
  expect(sent).toEqual([]);
});

test('an older read that is answered late does not show the switch as it was', async ({ page }) => {
  await open(page, 'is-read-too-late');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const { promise: isLate, resolve: late } = Promise.withResolvers<void>();
  // Coming back to the tab while the change is being saved reads the settings again.
  await answerPut(page, async (route) => {
    const before = page.waitForRequest(
      (request) => request.url().endsWith(SETTINGS) && request.method() === 'GET',
    );
    await page.route(SETTINGS, async (read) => {
      const answer = await read.fetch();
      late();
      await held;
      await read.fulfill({ response: answer }).catch(() => {});
    });
    await page.evaluate(() => void window.dispatchEvent(new Event('visibilitychange')));
    await before;
    await isLate;
    await route.continue();
  });
  await button(page, 'paused.turnOn').tap();
  await expect(group(page, 'paused')).toContainText(t('paused.on'));
  release();
  await page.waitForTimeout(500);
  await expect(group(page, 'paused')).toContainText(t('paused.on'));
});

test('a refusal says that nothing was changed, and shows how it stands', async ({ page }) => {
  await open(page, 'is-refused-a-switch');
  const detail = 'Too many requests. Try again in a minute.';
  await answerPut(page, async (route) => {
    await setDirectly(page, { automatic: true });
    await route.fulfill({ status: 429, json: { detail, codes: ['rate_limited'], fields: {} } });
  });
  await button(page, 'paused.turnOn').tap();
  const alert = group(page, 'paused').getByRole('alert');
  await expect(alert).toHaveText(t('settings.notChanged', { reason: detail }));
  await expect(page.getByRole('alert')).toHaveCount(1);
  await expect(group(page, 'paused')).toContainText(t('paused.off'));
  await expect(group(page, 'automatic')).toContainText(t('automatic.on'));
});

test('an answer that is lost is read again, and nothing is sent twice', async ({ page }) => {
  await open(page, 'loses-a-switch');
  const sent = await answerPut(page, async (route) => {
    await route.fetch();
    await route.abort();
  });
  await button(page, 'paused.turnOn').tap();
  await expect(page.getByRole('alert')).toHaveText(t('settings.lost'));
  await expect(group(page, 'paused')).toContainText(t('paused.on'));
  expect(sent).toHaveLength(1);
});

test('without any connection, the screen does not say how the switches stand', async ({ page }) => {
  await open(page, 'switches-offline');
  await answerPut(page, async (route) => {
    await page.route(SETTINGS, (read) => read.abort());
    await route.abort();
  });
  await button(page, 'paused.turnOn').tap();
  await expect(page.getByRole('alert')).toHaveText(t('settings.lostUnread'));
  // What cannot be read before is not sent.
  await button(page, 'paused.turnOn').tap();
  await expect(page.getByRole('alert')).toHaveText(
    t('settings.notChanged', { reason: t('error.unreachable') }),
  );
});

test('one switch at a time, also after leaving and coming back', async ({ page }) => {
  await open(page, 'switches-and-leaves');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const sent = await answerPut(page, async (route) => {
    await held;
    await route.continue();
  });
  await button(page, 'paused.turnOn').tap();
  await expect(page.getByText(t('settings.saving'))).toBeVisible();
  await page.getByRole('link', { name: t('settings.homeLink') }).tap();
  await page.getByRole('link', { name: t('home.settingsLink') }).tap();
  await expect(group(page, 'paused')).toContainText(t('settings.saving'));
  for (const key of ['automatic.turnOn', 'mcp_writes.turnOn', 'paused.turnOn'] as const)
    await expect(button(page, key)).toBeDisabled();
  release();
  await expect(group(page, 'paused')).toContainText(t('paused.on'));
  await expect(button(page, 'automatic.turnOn')).toBeEnabled();
  expect(sent).toEqual([{ ...OFF, paused: true }]);
});

test('in automatic mode Ninety accepts what a workout proposes, and the log says so', async ({
  page,
}) => {
  await open(page, 'lets-ninety-write');
  await startProgram(page);
  const waiting = await proposeSkip(page, 'deadlift');
  await button(page, 'automatic.turnOn').tap();
  await button(page, 'automatic.confirm').tap();
  await expect(group(page, 'automatic')).toContainText(t('automatic.on'));
  const data = { track: 'squat', result: 'missed_reps' };
  const workout: Schemas['Workout'] = await (
    await askAsAccount(page, 'POST', '/demo/workouts', data)
  ).json();
  expect(workout.status).toBe('counted');

  await page.getByRole('link', { name: t('settings.homeLink') }).tap();
  await expect(page.getByRole('article', { name: 'Squat', exact: true })).toContainText('week 2');
  await expect(page.getByText(t('home.held', { lift: 'Deadlift' }))).toBeVisible();
  await page.getByRole('link', { name: t('home.changesLink') }).tap();
  await page.getByRole('link', { name: /^After a workout, Squat, / }).tap();
  await expect(page.getByText(/^Accepted by Ninety, in automatic mode, /)).toBeVisible();
  await expect(button(page, 'undo.undo')).toBeEnabled();
  const change = await readChange(page, page.url().split('/').at(-1) ?? '');
  expect(change.applied_by).toBe('ninety');
  // What waited when it was turned on still waits.
  const { status } = await (await askAsAccount(page, 'GET', `/proposals/${waiting.id}`)).json();
  expect(status).toBe('pending');
});

/** Types a number into the form, which the tab keeps, and comes back to the settings. */
async function typeNumbers(page: Page) {
  await page.goto('/set-up');
  await page
    .getByRole('textbox', { name: /^Squat: / })
    .first()
    .fill('95');
  expect(await kept(page)).toContain('95');
  await page.goto('/settings');
}
const kept = (page: Page) => page.evaluate(() => sessionStorage.getItem('ninety.draft'));

async function deleteAccount(page: Page) {
  await button(page, 'delete.delete').tap();
  await button(page, 'delete.confirm').tap();
}

async function expectDeleted(page: Page) {
  await expect(page).toHaveURL('/sign-in');
  await expect(page.locator(':focus')).toHaveText(t('signIn.deleted'));
  expect(await page.evaluate(() => ({ ...sessionStorage }))).toEqual({});
}

const ask = (page: Page, held: string | null) =>
  page.request.get('/api/v1/session', { headers: { Authorization: `Bearer ${held}` } });

test('deleting the account signs out, and signing in again makes an empty one', async ({
  page,
}) => {
  await open(page, 'deletes-it-all');
  await startProgram(page);
  await acceptSkip(page, 'squat');
  await setDirectly(page, { paused: true });
  await typeNumbers(page);
  const held = await token(page);
  expect((await ask(page, held)).status()).toBe(200);
  await deleteAccount(page);
  await expectDeleted(page);
  expect((await ask(page, held)).status()).toBe(401);

  await signIn(page, 'deletes-it-all');
  await expect(button(page, 'home.setUp')).toBeVisible();
  expect(await readSettings(page)).toEqual(OFF);
  const { items } = await (await askAsAccount(page, 'GET', '/changes')).json();
  expect(items).toEqual([]);
  // It was said about the old account.
  await page.getByRole('link', { name: t('home.accessLink'), exact: true }).tap();
  await page.waitForTimeout(500);
  await button(page, 'home.signOut').tap();
  await expect(page).toHaveURL('/sign-in');
  await expect(page.getByText(t('signIn.deleted'))).toHaveCount(0);
});

test('a deletion whose answer is lost is recognised by the session that is gone', async ({
  page,
}) => {
  await open(page, 'loses-the-deletion');
  let sent = 0;
  await page.route(ACCOUNT, async (route) => {
    sent += 1;
    await route.fetch();
    await route.abort();
  });
  await deleteAccount(page);
  await expectDeleted(page);
  expect(sent).toBe(1);
});

test('a deletion that did not arrive says that the account is still there', async ({ page }) => {
  await open(page, 'is-still-there');
  await typeNumbers(page);
  let sent = 0;
  await page.route(ACCOUNT, async (route) => {
    sent += 1;
    await route.abort();
  });
  await deleteAccount(page);
  await expect(page.getByRole('alert')).toHaveText(t('delete.lost'));
  expect(await kept(page)).toContain('95');
  expect(sent).toBe(1);
  await page.unroute(ACCOUNT);
  await button(page, 'delete.confirm').tap();
  await expectDeleted(page);
});

test('a deletion that nobody could check is known to be done when it is sent again', async ({
  page,
}) => {
  await open(page, 'cannot-check-the-deletion');
  await page.route(ACCOUNT, async (route) => {
    await route.fetch();
    await page.route('/api/v1/session', (read) => read.abort());
    await route.abort();
  });
  await deleteAccount(page);
  await expect(page.getByRole('alert')).toHaveText(t('delete.lostUnread'));
  await page.unroute(ACCOUNT);
  await button(page, 'delete.confirm').tap();
  await expectDeleted(page);
});

test('a session that had ended is not taken for a deleted account', async ({ page }) => {
  await open(page, 'ended-elsewhere');
  const headers = { Authorization: `Bearer ${await token(page)}` };
  expect((await page.request.delete('/api/v1/session', { headers })).status()).toBe(204);
  await deleteAccount(page);
  await expect(page).toHaveURL('/sign-in');
  await expect(button(page, 'signIn.continue')).toBeEnabled();
  await expect(page.getByText(t('signIn.deleted'))).toHaveCount(0);
});

test('a refused deletion deletes nothing and says so', async ({ page }) => {
  await open(page, 'is-refused-a-deletion');
  const detail = 'Too many requests. Try again in a minute.';
  await page.route(ACCOUNT, (route) =>
    route.fulfill({ status: 429, json: { detail, codes: ['rate_limited'], fields: {} } }),
  );
  await deleteAccount(page);
  await expect(page.getByRole('alert')).toHaveText(t('delete.refused', { reason: detail }));
  await expect(page).toHaveURL('/settings');
});

test('leaving during a deletion drops nothing, and it ends at the sign-in page', async ({
  page,
}) => {
  await open(page, 'leaves-while-deleting');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  let sent = 0;
  await page.route(ACCOUNT, async (route) => {
    sent += 1;
    await held;
    await route.continue();
  });
  await deleteAccount(page);
  await expect(page.getByText(t('delete.deleting'))).toBeVisible();
  await page.getByRole('link', { name: t('settings.homeLink') }).tap();
  await page.getByRole('link', { name: t('home.settingsLink') }).tap();
  await expect(page.getByText(t('delete.deleting'))).toBeVisible();
  await expect(button(page, 'delete.delete')).toBeDisabled();
  release();
  await expectDeleted(page);
  expect(sent).toBe(1);
});

test('a deletion that is answered after signing out is still said', async ({ page }) => {
  await open(page, 'is-deleted-late');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const { promise: answered, resolve: isAnswered } = Promise.withResolvers<void>();
  await page.route(ACCOUNT, async (route) => {
    await held;
    await route.fulfill({ status: 204 });
    isAnswered();
  });
  await deleteAccount(page);
  await expect(page.getByText(t('delete.deleting'))).toBeVisible();
  await page.getByRole('link', { name: t('settings.homeLink') }).tap();
  await page.getByRole('link', { name: t('home.accessLink'), exact: true }).tap();
  await page.waitForTimeout(500);
  await button(page, 'home.signOut').tap();
  await expect(page).toHaveURL('/sign-in');
  release();
  await answered;
  await expect(page.getByText(t('signIn.deleted'))).toBeVisible();
});

test("another account's switches and data are untouched", async ({ page, openScreen }) => {
  const other = await openScreen(390, 844);
  await signIn(other, 'keeps-everything');
  await startProgram(other);
  await setDirectly(other, { paused: true });
  await open(page, 'goes-away');
  await expect(group(page, 'paused')).toContainText(t('paused.off'));
  await deleteAccount(page);
  await expectDeleted(page);
  expect(await readSettings(other)).toEqual({ ...OFF, paused: true });
  expect((await askAsAccount(other, 'GET', '/program')).status()).toBe(200);
});

for (const width of [390, 1280]) {
  test(`the settings fit ${width} pixels, with controls that can be hit`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await open(page, `measures-settings-${width}`);
    for (const key of ['automatic.turnOn', 'mcp_writes.turnOn', 'delete.delete'] as const) {
      await button(page, key).tap();
      const all = page.locator('button, a, [role="button"]');
      const boxes = await all.evaluateAll((every) => every.map((e) => e.getBoundingClientRect()));
      for (const { left, right, height } of boxes) {
        expect(left).toBeGreaterThanOrEqual(0);
        expect(right).toBeLessThanOrEqual(width);
        expect(height).toBeGreaterThanOrEqual(48);
      }
    }
  });
}
