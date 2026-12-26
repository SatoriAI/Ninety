import { expect, type Locator, type Page, type Route } from '@playwright/test';

import type { components } from '@/api/schema';
import { t, type MessageKey } from '@/i18n/t';

import { afterAWorkout } from '../../../browser-tests/afterAWorkout';
import {
  acceptDirectly,
  askAsAccount,
  moveHevy,
  proposeSamples,
  proposeSkip,
  readChange,
  startProgram,
} from '../../../browser-tests/asAccount';
import { expectEffect } from '../../../browser-tests/expectEffect';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

type Schemas = components['schemas'];

const ACCEPT = '**/api/v1/proposals/*/accept';
const LIFTS = ['Overhead press', 'Deadlift', 'Bench press', 'Squat'];

const button = (page: Page, key: MessageKey) =>
  page.getByRole('button', { name: t(key), exact: true });
const written = (page: Page, lift: string) =>
  page.getByRole('article', { name: lift, exact: true });
const state = (page: Page, status: Schemas['ProposalStatus']) =>
  page.getByText(t(`proposalState.${status}`));
const top = async (element: Locator) => (await element.boundingBox())?.y ?? NaN;

async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
}

async function accept(page: Page) {
  await button(page, 'accept.accept').tap();
  await button(page, 'accept.confirm').tap();
}

/** An account with a program whose routines are in Hevy. Returns the change that made it. */
async function withProgram(page: Page, user: string): Promise<string> {
  await signIn(page, user);
  return startProgram(page);
}

/** Counts what is sent to accept, and holds the answers back until `release`. */
async function holdAccept(page: Page) {
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const sent: string[] = [];
  await page.route(ACCEPT, async (route) => {
    sent.push(route.request().url());
    const answer = await route.fetch();
    await held;
    await route.fulfill({ response: answer });
  });
  return { sent, release };
}

test('a new program is set up, accepted, written, logged and on the home page', async ({
  page,
}) => {
  await signIn(page, 'accepts-a-program');
  await button(page, 'home.setUp').tap();
  await button(page, 'preview.useSamples').tap();
  await expect(page.getByText(t('setUp.demo'))).toBeVisible();
  await button(page, 'setUp.submit').tap();
  // The person is taken to the proposal, and the focus with them.
  await expect(page.locator(':focus')).toHaveText('New program');

  const says = page.getByText(`New routines in Hevy: 4 (${LIFTS.join(', ')})`);
  await expect(says).toBeVisible();
  await expect(page.getByText(t('accept.first'))).toBeVisible();
  await expect(page.getByText(t('proposal.replaces'))).toHaveCount(0);
  // Beside the action, which is on the first screen, and not at the foot of the page.
  expect(await top(page.getByText(t('accept.first')))).toBeLessThan(
    await top(button(page, 'accept.accept')),
  );
  await expect(button(page, 'accept.accept')).toBeInViewport({ ratio: 1 });
  await accept(page);
  await expect(state(page, 'applied')).toBeVisible();
  await expect(page.locator(':focus')).toHaveText(t('proposalState.applied'));
  await expect(page.getByText(t('change.finished'))).toBeVisible();
  for (const lift of LIFTS) await expect(written(page, lift)).toContainText(t('write.created'));
  await expect(button(page, 'change.tryAgain')).toHaveCount(0);
  await expect(button(page, 'accept.accept')).toHaveCount(0);

  await page.getByRole('link', { name: t('proposal.homeLink') }).tap();
  for (const lift of LIFTS) await expect(page.getByText(`${lift}: in Hevy`)).toBeVisible();
  await page.getByRole('link', { name: t('home.changesLink') }).tap();
  await page.getByRole('link', { name: /^New program, / }).tap();
  await expect(page).toHaveURL(/\/changes\/\d+$/);
  await expect(page.getByText(/^Accepted by you, /)).toBeVisible();
  await page.reload();
  // The heading is no control, so no ring is drawn around it.
  await expect(page.locator(':focus')).toHaveText('New program');
  await expect(page.locator(':focus')).toHaveCSS('outline', /0px solid/);
  const id = page.url().split('/').at(-1);
  const change: Schemas['Change'] = await (
    await askAsAccount(page, 'GET', `/changes/${id}`)
  ).json();
  await expectEffect(page, change.effect);
});

test('a routine that was changed in Hevy is replaced, and the change says so', async ({ page }) => {
  await withProgram(page, 'replaces-a-routine');
  await moveHevy(page, { renames: true });
  const { id } = await proposeSkip(page, 'overhead_press');
  await open(page, `/proposals/${id}`);
  await expect(page.getByText('Routines replaced in Hevy: 1 (Overhead press)')).toBeVisible();
  await expect(page.getByText(t('proposal.replaces'))).toBeVisible();
  await expect(page.getByText(t('accept.first'))).toHaveCount(0);
  await accept(page);
  await expect(written(page, 'Overhead press')).toContainText(t('write.replaced'));
  await expect(written(page, 'Overhead press')).toContainText(t('write.differed'));
  const next = await proposeSkip(page, 'squat');
  await open(page, `/proposals/${next.id}`);
  await accept(page);
  await expect(written(page, 'Squat')).toContainText(t('write.replaced'));
  await expect(written(page, 'Squat')).not.toContainText(t('write.differed'));
});

test('the same program again is not called the first change', async ({ page }) => {
  await withProgram(page, 'repeats-a-program');
  const again = await proposeSamples(page);
  expect(again).toMatchObject({ first_change: false, effect: { tracks: [], routines: [] } });
  await open(page, `/proposals/${again.id}`);
  await expect(page.getByText(t('effect.noRoutines')).first()).toBeVisible();
  await expect(page.getByText(t('accept.first'))).toHaveCount(0);
  await button(page, 'accept.accept').tap();
  await button(page, 'accept.confirmNoWrite').tap();
  await expect(state(page, 'applied')).toBeVisible();
  const { items } = await (await askAsAccount(page, 'GET', '/changes')).json();
  expect(items.map(({ can_undo }: Schemas['Change']) => can_undo)).toEqual([true, false]);
});

test('from the keyboard the focus follows the steps, and a held key accepts nothing', async ({
  page,
}) => {
  await signIn(page, 'uses-the-keyboard');
  const { id } = await proposeSamples(page);
  await open(page, `/proposals/${id}`);
  const { sent, release } = await holdAccept(page);
  release();
  const step = (key: MessageKey) => page.getByRole('group', { name: t(key), exact: true });
  await expect(page.locator(':focus')).toHaveText('New program');
  await button(page, 'accept.accept').focus();
  // Pressed once and held: the browser repeats the key.
  for (let repeated = 0; repeated < 5; repeated += 1) await page.keyboard.down('Enter');
  await page.keyboard.up('Enter');
  await expect(step('accept.secondStep')).toBeFocused();
  // The one that goes back comes first, and the one that acts last.
  await page.keyboard.press('Tab');
  await expect(button(page, 'accept.notNow')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(step('accept.firstStep')).toBeFocused();
  expect(sent).toEqual([]);
  await button(page, 'proposal.reject').focus();
  await page.keyboard.press('Enter');
  await expect(step('proposal.rejectStep')).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await button(page, 'proposal.keep').tap();
  await button(page, 'accept.accept').tap();
  for (const key of ['accept.notNow', 'proposal.reject', 'accept.confirm'] as const) {
    await page.keyboard.press('Tab');
    await expect(button(page, key)).toBeFocused();
  }
  await page.keyboard.press('Enter');
  await expect(state(page, 'applied')).toBeVisible();
  expect(sent).toHaveLength(1);
});

test('somebody who comes back while Hevy is being written to is not told that it did not answer', async ({
  page,
}) => {
  await signIn(page, 'comes-back-early');
  await moveHevy(page, { seconds: 4 });
  const { id } = await proposeSamples(page);
  const accepting = acceptDirectly(page, id);
  const read = async () => (await askAsAccount(page, 'GET', `/proposals/${id}`)).json();
  await expect.poll(async () => (await read()).status).toBe('applied');
  await open(page, `/proposals/${id}`);
  await expect(written(page, 'Squat')).toContainText('Not in Hevy yet.');
  await expect(page.getByText(/did not answer/)).toHaveCount(0);
  await accepting;
});

test('trying again without success says that it was tried, once it is known', async ({ page }) => {
  await signIn(page, 'tries-in-vain');
  await moveHevy(page, { most_routines: 2 });
  const { change_id } = await acceptDirectly(page, (await proposeSamples(page)).id);
  await open(page, `/changes/${change_id}`);
  await expect(page.getByText(/^Tried again/)).toHaveCount(0);
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const accepted = page.waitForResponse(ACCEPT);
  await page.route(`/api/v1/changes/${change_id}`, async (route) => {
    await held;
    await route.continue();
  });
  await button(page, 'change.tryAgain').tap();
  await (await accepted).finished();
  // Until the change is read, the old rows are not shown as what the try has done.
  await expect(page.getByText(t('change.loading'))).toBeVisible();
  await expect(page.getByText(/^Tried again/)).toHaveCount(0);
  await expect(page.getByRole('article', { name: 'Squat', exact: true })).toHaveCount(0);
  release();
  await expect(page.getByText(/^Tried again, .*20\d\d/)).toBeVisible();
  await expect(written(page, 'Squat')).toContainText(t('failure.hevy_routine_limit'));
});

for (const [how, fail, reason, mend] of [
  [
    'a lost connection',
    (page: Page, path: string) => page.route(path, (route) => route.abort()),
    t('error.unreachable'),
    (page: Page, path: string) => page.unroute(path),
  ],
  [
    'a 429',
    (page: Page, path: string) =>
      page.route(path, (route) =>
        route.fulfill({
          status: 429,
          json: { detail: 'Too many requests.', codes: ['rate_limited'], fields: {} },
        }),
      ),
    'Too many requests.',
    (page: Page, path: string) => page.unroute(path),
  ],
  [
    'a browser that is offline',
    (page: Page, path: string) =>
      // Offline once the try is answered, so the read does not even start.
      page.route(path, async (route) => {
        await page.context().setOffline(true);
        await route.abort();
      }),
    t('error.unreachable'),
    async (page: Page, path: string) => {
      await page.unroute(path);
      await page.context().setOffline(false);
    },
  ],
] as const) {
  test(`a try whose change cannot be read after it, by ${how}, claims nothing`, async ({
    page,
  }) => {
    await signIn(page, `cannot-read-after-${how.replaceAll(' ', '-')}`);
    await moveHevy(page, { most_routines: 2 });
    const { change_id } = await acceptDirectly(page, (await proposeSamples(page)).id);
    await open(page, `/changes/${change_id}`);
    await expect(written(page, 'Squat')).toContainText(t('failure.hevy_routine_limit'));
    await moveHevy(page, {});
    await fail(page, `/api/v1/changes/${change_id}`);
    await button(page, 'change.tryAgain').tap();
    await expect(page.getByRole('alert')).toHaveText(t('change.unread', { reason }));
    await expect(page.getByText(/^Tried again/)).toHaveCount(0);
    await expect(page.getByText(t('change.unfinished'))).toHaveCount(0);
    await expect(written(page, 'Squat')).toHaveCount(0);
    await mend(page, `/api/v1/changes/${change_id}`);
    // With the connection back it is read by itself, and the button stays where it is.
    await button(page, 'change.readAgain').tap();
    await expect(page.getByText(t('change.finished'))).toBeVisible();
    await expect(written(page, 'Squat')).toContainText(t('write.created'));
    await expect(page.getByRole('alert')).toHaveCount(0);
    await expect(button(page, 'change.readAgain')).toBeEnabled();
  });
}

test('a try whose answer is lost says how it stands only once that was read', async ({ page }) => {
  await signIn(page, 'loses-a-try');
  await moveHevy(page, { most_routines: 2 });
  const { change_id } = await acceptDirectly(page, (await proposeSamples(page)).id);
  await open(page, `/changes/${change_id}`);
  await page.route(ACCEPT, (route) => route.abort());
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route(`/api/v1/changes/${change_id}`, async (route) => {
    await held;
    await route.abort();
  });
  await button(page, 'change.tryAgain').tap();
  // The answer is lost and the change is not read yet, so nothing is said to be how it stands.
  await expect(page.getByText(t('change.loading'))).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(0);
  release();
  const reason = t('error.unreachable');
  await expect(page.getByRole('alert')).toHaveText(t('change.unread', { reason }));
  await page.unroute(`/api/v1/changes/${change_id}`);
  await button(page, 'change.readAgain').tap();
  await expect(page.getByRole('alert')).toHaveText(t('change.lost'));
  await expect(written(page, 'Squat')).toContainText(t('failure.hevy_routine_limit'));
});

test('a try is announced once, however often the change is read again', async ({ page }) => {
  await signIn(page, 'hears-it-once');
  await moveHevy(page, { writes: 'silent', spares: 2 });
  const { change_id } = await acceptDirectly(page, (await proposeSamples(page)).id);
  await page.clock.install();
  await open(page, `/changes/${change_id}`);
  await button(page, 'change.tryAgain').tap();
  await expect(page.getByText(/^Tried again/)).toBeVisible();
  await page.evaluate(() => {
    const watched = [...document.querySelectorAll('[role="status"]')];
    const changes = new MutationObserver((seen) => {
      document.body.dataset.announced = String(seen.length);
    });
    for (const region of watched)
      changes.observe(region, { childList: true, characterData: true, subtree: true });
  });
  for (let read = 0; read < 3; read += 1) {
    const answered = page.waitForResponse(`**/changes/${change_id}`);
    await page.clock.runFor(16_000);
    await (await answered).finished();
    // The app sets the time of its next read only after it has taken this one in.
    await page.waitForTimeout(200);
  }
  await expect(page.getByText(/^Tried again/)).toBeVisible();
  expect(await page.evaluate(() => document.body.dataset.announced)).toBeUndefined();
});

for (const [end, moods] of [
  ['fails again', { most_routines: 2 }],
  ['succeeds and the button goes', {}],
] as const) {
  test(`from the keyboard, the focus stays with the change when trying again ${end}`, async ({
    page,
  }) => {
    await signIn(page, `tries-by-key-and-${end.replaceAll(' ', '-')}`);
    await moveHevy(page, { most_routines: 2 });
    const { change_id } = await acceptDirectly(page, (await proposeSamples(page)).id);
    await moveHevy(page, moods);
    await open(page, `/changes/${change_id}`);
    await button(page, 'change.tryAgain').focus();
    await page.keyboard.press('Enter');
    const isDone = end === 'fails again' ? /^Tried again/ : t('change.finished');
    await expect(page.getByText(isDone)).toBeVisible();
    await expect(page.getByRole('group', { name: t('change.writes') })).toBeFocused();
  });
}

test('two presses before the button is drawn disabled send one request', async ({ page }) => {
  await signIn(page, 'presses-twice-at-once');
  await moveHevy(page, { most_routines: 2 });
  const { change_id } = await acceptDirectly(page, (await proposeSamples(page)).id);
  await open(page, `/changes/${change_id}`);
  const { sent, release } = await holdAccept(page);
  await button(page, 'change.tryAgain').evaluate((element: HTMLElement) => {
    element.click();
    element.click();
  });
  await expect(page.getByText(t('accept.writing'))).toBeVisible();
  release();
  await expect(page.getByText(/^Tried again/)).toBeVisible();
  expect(sent).toHaveLength(1);
});

test('accepting takes two steps', async ({ page }) => {
  await signIn(page, 'thinks-again');
  const { id } = await proposeSamples(page);
  await open(page, `/proposals/${id}`);
  await button(page, 'accept.accept').tap();
  await button(page, 'accept.notNow').tap();
  await expect(button(page, 'accept.confirm')).toHaveCount(0);
  await expect(button(page, 'proposal.reject')).toBeEnabled();
  expect(await (await askAsAccount(page, 'GET', `/proposals/${id}`)).json()).toMatchObject({
    status: 'pending',
  });
});

test('a change that writes nothing does not speak of writing', async ({ page }) => {
  await withProgram(page, 'changes-a-setting');
  const { preferences } = await (await askAsAccount(page, 'GET', '/program')).json();
  const data = { ...preferences, tm_ratio: 85 };
  const { id } = await (await askAsAccount(page, 'POST', '/program/preferences', data)).json();
  await open(page, `/proposals/${id}`);
  await button(page, 'accept.accept').tap();
  await expect(button(page, 'accept.confirm')).toHaveCount(0);
  await button(page, 'accept.confirmNoWrite').tap();
  await expect(state(page, 'applied')).toBeVisible();
  await expect(page.getByRole('heading', { name: t('change.writes') })).toHaveCount(0);
});

test('a silent Hevy leaves routines pending, the screen reads again calmly, and stops', async ({
  page,
}) => {
  await signIn(page, 'waits-for-hevy');
  await moveHevy(page, { writes: 'silent', spares: 2 });
  const { id } = await proposeSamples(page);
  await page.clock.install();
  await open(page, `/proposals/${id}`);
  await accept(page);
  await expect(written(page, 'Deadlift')).toContainText(t('write.created'));
  await expect(written(page, 'Bench press')).toContainText(t('write.pending'));
  await expect(written(page, 'Squat')).toContainText(t('write.pending'));
  await expect(page.getByText(t('change.unfinished'))).toBeVisible();

  let reads = 0;
  page.on('request', (request) => {
    if (/\/api\/v1\/changes\/\d+$/.test(request.url())) reads += 1;
  });
  await page.clock.runFor(14_000);
  expect(reads).toBe(0);
  // What the server does by itself, a while later.
  await moveHevy(page, {});
  await acceptDirectly(page, id);
  await page.clock.runFor(16_000);
  await expect(page.getByText(t('change.finished'))).toBeVisible();
  await expect(written(page, 'Squat')).toContainText(t('write.created'));
  const read = reads;
  expect(read).toBeGreaterThan(0);
  await page.clock.runFor(60_000);
  expect(reads).toBe(read);
});

for (const [reason, moods] of [
  ['hevy_routine_limit', { most_routines: 2 }],
  ['hevy_refused', { writes: 'refuses', spares: 2 }],
  ['hevy_not_connected', { writes: 'signed_out', spares: 2 }],
] as const) {
  test(`a routine that failed with ${reason} says what to do`, async ({ page }) => {
    await signIn(page, `fails-with-${reason}`);
    await moveHevy(page, moods);
    const { id } = await proposeSamples(page);
    await open(page, `/proposals/${id}`);
    await accept(page);
    await expect(state(page, 'applied')).toBeVisible();
    await expect(written(page, 'Overhead press')).toContainText(t('write.created'));
    await expect(written(page, 'Squat')).toContainText(t(`failure.${reason}`));
    await expect(button(page, 'change.tryAgain')).toBeEnabled();
    await expect(page.getByText(/^Tried again/)).toHaveCount(0);
    const signIns = reason === 'hevy_not_connected' ? 1 : 0;
    await expect(button(page, 'signIn.continue')).toHaveCount(signIns);
    await page.getByRole('link', { name: t('proposal.homeLink') }).tap();
    await expect(page.getByText('Overhead press: in Hevy')).toBeVisible();
    await page.getByRole('link', { name: 'Squat: not written into Hevy' }).tap();
    await expect(page).toHaveURL(/\/changes\/\d+$/);
    await expect(written(page, 'Squat')).toContainText(t(`failure.${reason}`));
  });
}

test('trying again writes only what is missing, and nothing else is sent meanwhile', async ({
  page,
}) => {
  await signIn(page, 'tries-again');
  await moveHevy(page, { most_routines: 2 });
  const { change_id } = await acceptDirectly(page, (await proposeSamples(page)).id);
  await moveHevy(page, {});
  await open(page, `/changes/${change_id}`);
  const { sent, release } = await holdAccept(page);
  await button(page, 'change.tryAgain').tap();
  await expect(page.getByText(t('accept.writing'))).toBeVisible();
  await expect(button(page, 'change.tryAgain')).toBeDisabled();
  release();
  await expect(page.getByText(t('change.finished'))).toBeVisible();
  for (const lift of LIFTS) await expect(written(page, lift)).toContainText(t('write.created'));
  expect(sent).toHaveLength(1);
});

test('a routine that a newer change writes is not tried again by the older one', async ({
  page,
}) => {
  await withProgram(page, 'has-a-newer-change');
  await moveHevy(page, { writes: 'silent' });
  const older = await acceptDirectly(page, (await proposeSkip(page, 'squat')).id);
  const newer = await acceptDirectly(page, (await proposeSkip(page, 'squat')).id);
  await open(page, `/changes/${older.change_id}`);
  await expect(page.getByText(t('change.finished'))).toBeVisible();
  await expect(button(page, 'change.tryAgain')).toHaveCount(0);
  await expect(written(page, 'Squat')).toHaveText(
    `Squat${t('failure.taken_over')}${t('write.takenBy')}`,
  );
  // The worker, which does not run here, says it in the change itself on its next round.
  const change = await readChange(page, older.change_id ?? '');
  const routines = change.routines.map((write) => ({
    ...write,
    hevy: 'failed',
    failure: 'taken_over',
  }));
  await page.route(`/api/v1/changes/${older.change_id}`, (route) =>
    route.fulfill({ json: { ...change, routines } }),
  );
  await page.reload();
  await expect(written(page, 'Squat')).toContainText(t('failure.taken_over'));
  await expect(button(page, 'change.tryAgain')).toHaveCount(0);
  await page.getByRole('link', { name: t('write.takenBy') }).tap();
  await expect(page).toHaveURL(`/changes/${newer.change_id}`);
  await expect(button(page, 'change.tryAgain')).toBeEnabled();
});

test('an answer that is lost after Hevy was written to is read again, and nothing is sent twice', async ({
  page,
}) => {
  await signIn(page, 'loses-the-answer');
  const { id } = await proposeSamples(page);
  await open(page, `/proposals/${id}`);
  let sent = 0;
  await page.route(ACCEPT, async (route) => {
    sent += 1;
    await route.fetch();
    await route.abort();
  });
  await accept(page);
  await expect(state(page, 'applied')).toBeVisible();
  await expect(page.getByText(t('change.finished'))).toBeVisible();
  expect(sent).toBe(1);
});

for (const [how, answer] of [
  ['no connection', (route: Route) => route.abort()],
  ['a proxy that gives up', (route: Route) => route.fulfill({ status: 502, body: '<html>' })],
  [
    'an error of ours',
    (route: Route) =>
      route.fulfill({
        status: 500,
        json: { detail: 'Something went wrong.', codes: ['internal_error'], fields: {} },
      }),
  ],
] as const) {
  test(`accepting with ${how} says how it stands, and is sent again only when asked`, async ({
    page,
  }) => {
    await signIn(page, `is-cut-off-by-${how.replaceAll(' ', '-')}`);
    const { id } = await proposeSamples(page);
    await open(page, `/proposals/${id}`);
    let sent = 0;
    await page.route(ACCEPT, async (route) => {
      sent += 1;
      await answer(route);
    });
    await accept(page);
    await expect(page.getByRole('alert')).toHaveText(t('accept.lost'));
    await expect(state(page, 'pending')).toBeVisible();
    expect(sent).toBe(1);
    await page.unroute(ACCEPT);
    await button(page, 'accept.confirm').tap();
    await expect(state(page, 'applied')).toBeVisible();
  });
}

test('when nothing can be read either, the screen does not say how it stands', async ({ page }) => {
  await signIn(page, 'is-offline');
  const { id } = await proposeSamples(page);
  await open(page, `/proposals/${id}`);
  await page.route(ACCEPT, async (route) => {
    await page.route(`/api/v1/proposals/${id}`, (read) => read.abort());
    await route.abort();
  });
  await accept(page);
  await expect(page.getByRole('alert')).toHaveText(t('write.lostUnread'));
  // Before it is sent, a proposal that cannot be read is not accepted.
  await button(page, 'accept.confirm').tap();
  await expect(page.getByRole('alert')).toHaveText(t('error.unreachable'));
});

test('trying again without an answer says that the change was read, also when the proposal was not', async ({
  page,
}) => {
  await signIn(page, 'tries-without-an-answer');
  await moveHevy(page, { most_routines: 2 });
  const { id, change_id } = await acceptDirectly(page, (await proposeSamples(page)).id);
  await open(page, `/changes/${change_id}`);
  await page.route(`/api/v1/proposals/${id}`, (route) => route.abort());
  await page.route(ACCEPT, (route) => route.abort());
  await button(page, 'change.tryAgain').tap();
  await expect(page.getByRole('alert')).toHaveText(t('change.lost'));
  await expect(written(page, 'Overhead press')).toContainText(t('write.created'));
});

test('leaving and coming back during the wait finds it, and nothing else can be sent', async ({
  page,
}) => {
  await signIn(page, 'leaves-and-returns');
  const { id } = await proposeSamples(page);
  await page.getByRole('link', { name: t('home.proposalsLink') }).tap();
  await page.getByRole('link', { name: /^New program: Waiting/ }).tap();
  const { sent, release } = await holdAccept(page);
  // Until the answer, the server has not said that anything changed.
  await page.route(`/api/v1/proposals/${id}`, async (route) => {
    const proposal = await (await route.fetch()).json();
    const waiting = { status: 'pending', change_id: null, decided_at: null };
    await route.fulfill({ json: { ...proposal, ...waiting } });
  });
  await accept(page);
  await expect(page.getByText(t('accept.writing'))).toBeVisible();
  await expect(button(page, 'accept.confirm')).toBeDisabled();
  await expect(button(page, 'accept.notNow')).toBeDisabled();
  await page.getByRole('link', { name: t('proposal.listLink') }).tap();
  await page.getByRole('link', { name: /^New program: / }).tap();
  await expect(page.getByText(t('accept.writing'))).toBeVisible();
  await expect(button(page, 'accept.accept')).toBeDisabled();
  await expect(button(page, 'proposal.reject')).toBeDisabled();
  await page.unroute(`/api/v1/proposals/${id}`);
  release();
  await expect(state(page, 'applied')).toBeVisible();
  await expect(page.getByText(t('change.finished'))).toBeVisible();
  expect(sent).toHaveLength(1);
});

test('the home page is read again when accepting ends there', async ({ page }) => {
  await signIn(page, 'waits-at-home');
  const { id } = await proposeSamples(page);
  await open(page, `/proposals/${id}`);
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route(ACCEPT, async (route) => {
    await held;
    await route.continue();
  });
  await accept(page);
  await expect(page.getByText(t('accept.writing'))).toBeVisible();
  await page.getByRole('link', { name: t('proposal.homeLink') }).tap();
  await expect(button(page, 'home.setUp')).toBeVisible();
  await expect(page.getByRole('link', { name: /^New program: Waiting/ })).toBeVisible();
  release();
  await expect(page.getByText('Squat: in Hevy')).toBeVisible();
  await expect(page.getByText(t('home.noPending'))).toBeVisible();
});

test('Hevy that cannot be reached, or lets nobody in, changes nothing and says so', async ({
  page,
}) => {
  await signIn(page, 'is-refused-by-hevy');
  const { id } = await proposeSamples(page);
  await open(page, `/proposals/${id}`);
  await moveHevy(page, { reads: 'silent' });
  await accept(page);
  await expect(page.getByRole('alert')).toHaveText(
    'Hevy cannot be reached. Nothing was changed. Try again later.',
  );
  await expect(state(page, 'pending')).toBeVisible();
  await expect(button(page, 'signIn.continue')).toHaveCount(0);
  await moveHevy(page, { reads: 'signed_out' });
  await button(page, 'accept.confirm').tap();
  await expect(page.getByRole('alert')).toHaveText('Hevy no longer lets Ninety in. Sign in again.');
  await expect(button(page, 'signIn.continue')).toBeEnabled();
  await expect(state(page, 'pending')).toBeVisible();
});

test('too many requests are a calm sentence beside the action', async ({ page }) => {
  await signIn(page, 'asks-too-often');
  const { id } = await proposeSamples(page);
  await open(page, `/proposals/${id}`);
  const detail = 'Too many requests. Try again in a minute.';
  await page.route(ACCEPT, (route) =>
    route.fulfill({ status: 429, json: { detail, codes: ['rate_limited'], fields: {} } }),
  );
  await accept(page);
  await expect(page.getByRole('alert')).toHaveText(detail);
  await expect(button(page, 'accept.confirm')).toBeEnabled();
});

test('a proposal that was rejected elsewhere is read before it is sent', async ({ page }) => {
  await signIn(page, 'accepts-a-rejected-one');
  const { id } = await proposeSamples(page);
  await open(page, `/proposals/${id}`);
  const { sent } = await holdAccept(page);
  expect((await askAsAccount(page, 'POST', `/proposals/${id}/reject`)).ok()).toBe(true);
  await accept(page);
  await expect(state(page, 'rejected')).toBeVisible();
  await expect(button(page, 'accept.confirm')).toHaveCount(0);
  expect(sent).toEqual([]);
});

for (const status of ['stale', 'rejected'] as const) {
  test(`a proposal that turns ${status} while it is sent is read again`, async ({ page }) => {
    await signIn(page, `turns-${status}`);
    const proposal = await proposeSamples(page);
    await open(page, `/proposals/${proposal.id}`);
    await page.route(ACCEPT, async (route) => {
      await page.route(`/api/v1/proposals/${proposal.id}`, (read) =>
        read.fulfill({ json: { ...proposal, status } }),
      );
      const codes = [`proposal_${status}`];
      await route.fulfill({ status: 409, json: { detail: 'Too late.', codes, fields: {} } });
    });
    await accept(page);
    await expect(state(page, status)).toBeVisible();
    await expect(button(page, 'accept.confirm')).toHaveCount(0);
  });
}

test('an effect that changed since it was read is shown, and nothing is sent', async ({ page }) => {
  await signIn(page, 'reads-an-old-effect');
  const proposal = await proposeSamples(page);
  await open(page, `/proposals/${proposal.id}`);
  const { sent, release } = await holdAccept(page);
  release();
  const [first, ...others] = proposal.effect.tracks;
  if (!first) throw new Error('The API proposed no lifts.');
  const weight = { amount: '46.25', unit: 'kg' } as const;
  const training_max = { weight, explanation: 'TM 46.25 kg, calculated again' };
  const moved = { ...first, after: { ...first.after, training_max } };
  const effect = { ...proposal.effect, tracks: [moved, ...others] };
  await page.route(`/api/v1/proposals/${proposal.id}`, (route) =>
    route.fulfill({ json: { ...proposal, effect } }),
  );
  await accept(page);
  await expect(page.getByText(t('accept.changed'))).toBeVisible();
  await expect(page.getByText(training_max.explanation)).toBeVisible();
  await expect(button(page, 'accept.confirm')).toHaveCount(0);
  expect(sent).toEqual([]);
  // Read, it can be accepted.
  await button(page, 'accept.accept').tap();
  // The notice stays, so that nothing moves under the hand.
  await expect(page.getByText(t('accept.changed'))).toBeVisible();
  await page.unroute(`/api/v1/proposals/${proposal.id}`);
  await page.route(`/api/v1/proposals/${proposal.id}`, async (route) => {
    const now = await askAsAccount(page, 'GET', `/proposals/${proposal.id}`);
    const read = await now.json();
    await route.fulfill({ json: read.status === 'pending' ? { ...read, effect } : read });
  });
  await button(page, 'accept.confirm').tap();
  await expect(state(page, 'applied')).toBeVisible();
  expect(sent).toHaveLength(1);
  await page.unrouteAll({ behavior: 'wait' });
});

test('weights that no arithmetic survives are on the change as the API wrote them', async ({
  page,
}) => {
  await signIn(page, 'reads-a-strange-change');
  const proposal = await proposeSamples(page);
  const id = (await acceptDirectly(page, proposal.id)).change_id;
  const change: Schemas['Change'] = await (
    await askAsAccount(page, 'GET', `/changes/${id}`)
  ).json();
  const { effect } = afterAWorkout(proposal);
  await page.route(`/api/v1/changes/${id}`, (route) =>
    route.fulfill({ json: { ...change, workout_id: '1', effect } }),
  );
  await open(page, `/changes/${id}`);
  await expect(page.getByRole('heading', { name: t('effect.verdicts') })).toBeVisible();
  await expectEffect(page, effect);
});

test("another account's change and an unknown one are not found", async ({ page, browser }) => {
  const id = await withProgram(page, 'owns-a-change');
  const context = await browser.newContext({ baseURL: new URL(page.url()).origin, hasTouch: true });
  const other = await context.newPage();
  await signIn(other, 'owns-no-change');
  for (const asked of [id, '999999999', 'made-up']) {
    await other.goto(`/changes/${asked}`);
    await expect(other.getByRole('heading', { level: 1 })).toHaveText(t('change.notFound'));
  }
  await other.getByRole('link', { name: t('change.listLink') }).tap();
  await expect(other.getByText(t('changes.none'))).toBeVisible();
  await context.close();
});

test('the changes are newest first and go on page by page', async ({ page }) => {
  test.setTimeout(90_000);
  const ids = [await withProgram(page, 'has-many-changes')];
  for (let made = 0; made < 20; made += 1) {
    const { change_id } = await acceptDirectly(page, (await proposeSkip(page, 'squat')).id);
    ids.unshift(change_id ?? '');
  }
  await page.goto('/changes');
  const rows = page.getByRole('link', { name: /20\d\d/ });
  await expect(rows).toHaveCount(20);
  await expect(rows.first()).toHaveText(/^Skip a week, Squat, /);
  await button(page, 'changes.more').tap();
  await expect(rows).toHaveCount(21);
  const shown = await rows.evaluateAll((all) => all.map((e) => e.getAttribute('href')));
  expect(shown).toEqual(ids.map((id) => `/changes/${id}`));
});

for (const width of [390, 1280]) {
  test(`accepting and a change fit ${width} pixels, with controls that can be hit`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await signIn(page, `measures-a-change-${width}`);
    await moveHevy(page, { most_routines: 2 });
    const { id } = await proposeSamples(page);
    const measure = async () => {
      const all = page.locator('button, a, [role="button"], [role="article"]');
      const boxes = await all.evaluateAll((every) => every.map((e) => e.getBoundingClientRect()));
      for (const { left, right, height } of boxes) {
        expect(left).toBeGreaterThanOrEqual(0);
        expect(right).toBeLessThanOrEqual(width);
        expect(height).toBeGreaterThanOrEqual(48);
      }
    };
    await open(page, `/proposals/${id}`);
    await button(page, 'accept.accept').tap();
    await measure();
    await button(page, 'accept.confirm').tap();
    await expect(button(page, 'change.tryAgain')).toBeVisible();
    await measure();
    await page.goto('/');
    await expect(page.getByRole('link', { name: 'Squat: not written into Hevy' })).toBeVisible();
    await measure();
    await page.goto('/changes');
    await expect(page.getByRole('link', { name: /^New program, / })).toBeVisible();
    await measure();
  });
}
