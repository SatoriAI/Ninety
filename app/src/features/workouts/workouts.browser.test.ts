import { expect, type Page, type Route } from '@playwright/test';

import type { components } from '@/api/schema';
import { say } from '@/features/privacy/say';
import { t, type MessageKey } from '@/i18n/t';

import {
  acceptDirectly,
  askAsAccount,
  moveHevy,
  proposeSkip,
  readHevy,
  setDirectly,
  simulate,
  startProgram,
  train,
  undoDirectly,
} from '../../../browser-tests/asAccount';
import { expectEffect } from '../../../browser-tests/expectEffect';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

type Schemas = components['schemas'];

const RECALCULATE = '/api/v1/recalculations';
const SIMULATE = '/api/v1/demo/workouts';

const button = (page: Page, key: MessageKey) =>
  page.getByRole('button', { name: t(key), exact: true });
const option = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const alert = (page: Page) => page.getByRole('alert');

async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
}

async function read<T>(page: Page, path: string): Promise<T> {
  return (await askAsAccount(page, 'GET', path)).json();
}

/** Signs in with a demo program whose routines are in the stand-in for Hevy. */
async function begin(page: Page, user: string) {
  await signIn(page, user);
  await startProgram(page);
}

async function reject(page: Page, id: string | null) {
  expect((await askAsAccount(page, 'POST', `/proposals/${id}/reject`)).status()).toBe(200);
}

/** Counts what is sent to an address, and answers it. */
async function count(page: Page, path: string, answer: (route: Route) => unknown) {
  const sent: unknown[] = [];
  await page.route(path, async (route) => {
    sent.push(route.request().postDataJSON());
    await answer(route);
  });
  return sent;
}

test('each kind of simulated workout is in the list, on its screen, and leads on', async ({
  page,
}) => {
  await begin(page, 'simulates-each-kind');
  await page.goto('/');
  await expect(page.getByText(t('workouts.none'))).toBeVisible();
  await page.getByRole('link', { name: t('home.workoutsLink') }).tap();
  await expect(page.getByText(say('workouts.kept'))).toBeVisible();
  for (const key of ['simulate.does', 'simulate.real', 'judging.asks'] as const)
    await expect(page.getByText(t(key))).toBeVisible();

  for (const [lift, result, says, verdict] of [
    ['Squat', 'as_planned', t('workoutStatus.proposed'), 'Squat: week completed'],
    ['Deadlift', 'missed_reps', t('workoutStatus.proposed'), /^Deadlift: week completed with/],
    ['Bench press', 'partial', /^It moved no lift: not every main set/, /2 of 3 main sets/],
  ] as const) {
    await option(page, lift).tap();
    await option(page, t(`simulatedResult.${result}`)).tap();
    await button(page, 'simulate.act').tap();
    await expect(page).toHaveURL(/\/workouts\/\d+$/);
    await expect(page.getByRole('note')).toHaveText(says);
    await expect(page.getByText(verdict)).toBeVisible();
    await expect(page.getByText(t('workout.noSetsDemo'))).toBeVisible();
    // Nobody can read it from Hevy again.
    await expect(button(page, 'recalculate.act')).toHaveCount(0);
    await expect(button(page, 'count.act')).toHaveCount(result === 'partial' ? 1 : 0);
    await page.getByRole('link', { name: t('workout.listLink') }).tap();
  }
  const rows = page.getByRole('link', { name: /^Simulated, / });
  await expect(rows).toHaveText([
    /Bench press, .*: It moved no/,
    /Deadlift, /,
    /Squat, .*waits for/,
  ]);

  await rows.nth(2).tap();
  await page.getByRole('link', { name: /^After a workout, Squat: Waiting/ }).tap();
  await expect(button(page, 'accept.accept')).toBeEnabled();
  const id = page.url().split('/').at(-1) ?? '';
  await acceptDirectly(page, id);
  await page.goto('/workouts');
  await rows.nth(2).tap();
  await expect(page.getByRole('note')).toHaveText(t('workoutStatus.counted'));
  await page.getByRole('link', { name: /^The change: After a workout, Squat, / }).tap();
  await expect(page.getByText(/^Accepted by you, /)).toBeVisible();
  await page.goto('/');
  await expect(page.getByText(/^Simulated, Bench press, .*: It moved no lift: /)).toBeVisible();
});

test('with automatic mode on, a simulated workout takes two steps and is written', async ({
  page,
}) => {
  await begin(page, 'simulates-by-itself');
  await setDirectly(page, { automatic: true });
  const held = await readHevy(page);
  await open(page, '/workouts');
  await expect(page.getByText(t('judging.automatic'))).toBeVisible();
  const sent = await count(page, SIMULATE, (route) => route.continue());
  await option(page, 'Squat').tap();
  await button(page, 'simulate.act').tap();
  expect(sent).toEqual([]);
  await button(page, 'simulate.confirm').tap();
  await expect(page.getByRole('note')).toHaveText(t('workoutStatus.counted'));
  expect(sent).toEqual([{ track: 'squat', result: 'as_planned' }]);
  expect(await readHevy(page)).not.toEqual(held);
  await page.getByRole('link', { name: /^The change: / }).tap();
  await expect(page.getByText(/^Accepted by Ninety, in automatic mode, /)).toBeVisible();
});

test('a program that is no demo takes no simulated workout', async ({ page }) => {
  await begin(page, 'trains-for-real');
  const program = await read<Schemas['Program']>(page, '/program');
  await page.route('/api/v1/program', (route) =>
    route.fulfill({ json: { ...program, demo: false } }),
  );
  await open(page, '/workouts');
  await expect(page.getByText(t('workouts.none'))).toBeVisible();
  await expect(button(page, 'simulate.act')).toHaveCount(0);
});

test('a simulated workout without an answer is looked for in the list and not sent again', async ({
  page,
}) => {
  await begin(page, 'loses-a-simulation');
  await open(page, '/workouts');
  const sent = await count(page, SIMULATE, async (route) => {
    await route.fetch();
    await route.abort();
  });
  await button(page, 'simulate.act').tap();
  await expect(alert(page)).toHaveText(t('simulate.lost'));
  await expect(page.getByRole('link', { name: /^Simulated, / })).toHaveCount(1);
  expect(sent).toHaveLength(1);

  // Sending it again would make another one, so that is never called safe.
  await page.route('/api/v1/workouts?**', (route) => route.abort());
  await page.route('/api/v1/workouts', (route) => route.abort());
  await button(page, 'simulate.act').tap();
  await expect.poll(() => sent.length).toBe(2);
  await expect(button(page, 'simulate.act')).toBeEnabled();
  await expect(alert(page).filter({ hasText: t('simulate.lost') })).toBeVisible();
  await expect(page.getByText(t('write.lostUnread'))).toHaveCount(0);
});

test('a held workout is counted by hand, which waits also in automatic mode', async ({ page }) => {
  await begin(page, 'counts-by-hand');
  await setDirectly(page, { automatic: true });
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await open(page, `/workouts/${id}`);
  await expect(page.getByRole('note')).toHaveText(/^It moved no lift: not every main set/);
  await expect(page.getByText(t('workout.noSets'))).toBeVisible();
  for (const key of ['count.does', 'count.noSets', 'count.missed', 'count.waits'] as const)
    await expect(page.getByText(t(key))).toBeVisible();
  // It was judged for one lift, so there is nothing to choose.
  await expect(option(page, 'Deadlift')).toHaveCount(0);
  await option(page, t('countOutcome.complete_missed')).tap();
  await button(page, 'count.act').tap();
  await expect(page).toHaveURL(/\/proposals\/\d+$/);
  await expect(page.locator(':focus')).toHaveText(t('proposalKind.count_anyway'));
  await expect(page.getByText(t('proposalState.pending'))).toBeVisible();
  const proposal = await read<Schemas['Proposal']>(page, new URL(page.url()).pathname);
  expect(proposal.effect.verdicts).toMatchObject([{ track: 'squat', outcome: 'complete_missed' }]);
  await open(page, `/workouts/${id}`);
  await expect(page.getByRole('note')).toHaveText(t('workoutStatus.proposed'));
  await expect(button(page, 'count.act')).toHaveCount(0);
});

test('a workout from no Ninety routine is counted for the lift that is chosen', async ({
  page,
}) => {
  await begin(page, 'trains-freely');
  const { id } = await train(page, { lift: 'Squat', freely: true });
  await open(page, `/workouts/${id}`);
  await expect(page.getByRole('note')).toHaveText(/not from a Ninety routine/);
  const sent = await count(page, '**/count', (route) => route.continue());
  await button(page, 'count.act').tap();
  await expect(alert(page)).toHaveText(t('count.noLift'));
  expect(sent).toEqual([]);
  await option(page, 'Deadlift').tap();
  await expect(alert(page)).toHaveCount(0);
  await button(page, 'count.act').tap();
  await expect(page).toHaveURL(/\/proposals\/\d+$/);
  expect(sent).toEqual([{ track: 'deadlift', outcome: 'complete' }]);
});

test('counting for a lift that a proposal holds leads to that proposal', async ({ page }) => {
  await begin(page, 'counts-what-is-held');
  const { id } = await train(page, { lift: 'Squat', freely: true });
  await open(page, `/workouts/${id}`);
  const { id: waiting } = await proposeSkip(page, 'squat');
  await option(page, 'Squat').tap();
  await button(page, 'count.act').tap();
  await expect(alert(page)).toContainText('waits for a decision');
  await page.getByRole('link', { name: t('count.waitingLink') }).tap();
  await expect(page).toHaveURL(`/proposals/${waiting}`);
});

test('a count without an answer is read again, and what it became is said', async ({ page }) => {
  await begin(page, 'loses-a-count');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await open(page, `/workouts/${id}`);
  const sent = await count(page, '**/count', async (route) => {
    await route.fetch();
    await route.abort();
  });
  await button(page, 'count.act').tap();
  await expect(page.locator(':focus')).toHaveText(t('workoutStatus.proposed'));
  await expect(alert(page)).toHaveText(t('workout.lost'));
  await expect(button(page, 'count.act')).toHaveCount(0);
  expect(sent).toHaveLength(1);
});

test('recalculating takes one step while automatic mode is off, and its proposal waits', async ({
  page,
}) => {
  await begin(page, 'judges-again');
  await setDirectly(page, { paused: true });
  const { id, held } = await train(page, { lift: 'Squat' });
  expect(held).toBe('paused');
  await setDirectly(page, { paused: false });
  const inHevy = await readHevy(page);
  await open(page, `/workouts/${id}`);
  await expect(page.getByRole('note')).toHaveText(
    t('workout.held', { reason: 'Ninety was paused' }),
  );
  await expect(page.getByText(t('recalculate.does'))).toBeVisible();
  await expect(page.getByText(t('judging.asks'))).toBeVisible();
  await button(page, 'recalculate.act').tap();
  await expect(page.locator(':focus')).toHaveText(t('workoutStatus.proposed'));
  await expect(page.getByText(/^Judged again, /)).toBeVisible();
  await expect(page.getByRole('link', { name: /^After a workout, Squat: Waiting/ })).toBeVisible();
  await expect(button(page, 'recalculate.act')).toHaveCount(0);
  expect(await readHevy(page)).toEqual(inHevy);
});

test('recalculating takes two steps while automatic mode is on, and is written at once', async ({
  page,
}) => {
  await begin(page, 'judges-by-itself');
  await setDirectly(page, { paused: true });
  const { id } = await train(page, { lift: 'Squat' });
  await setDirectly(page, { paused: false, automatic: true });
  const inHevy = await readHevy(page);
  await open(page, `/workouts/${id}`);
  await expect(page.getByText(t('judging.automatic'))).toBeVisible();
  const sent = await count(page, RECALCULATE, (route) => route.continue());
  await button(page, 'recalculate.act').tap();
  expect(sent).toEqual([]);
  await button(page, 'recalculate.confirm').tap();
  await expect(page.locator(':focus')).toHaveText(t('workoutStatus.counted'));
  expect(sent).toEqual([{ workout_id: id }]);
  await page.getByRole('link', { name: /^The change: / }).tap();
  await expect(page.getByText(/^Accepted by Ninety, in automatic mode, /)).toBeVisible();
  expect(await readHevy(page)).not.toEqual(inHevy);
});

for (const how of ['rejected', 'undone'] as const) {
  test(`a workout that was ${how} is judged again in one step, and its proposal waits`, async ({
    page,
  }) => {
    await begin(page, `was-${how}`);
    const { id, proposal_id } = await train(page, { lift: 'Squat' });
    if (how === 'rejected') await reject(page, proposal_id);
    else {
      const { change_id } = await acceptDirectly(page, proposal_id ?? '');
      await undoDirectly(page, change_id ?? '');
    }
    await setDirectly(page, { automatic: true });
    await open(page, `/workouts/${id}`);
    await expect(page.getByRole('note')).toHaveText(t(`workoutStatus.${how}`));
    await expect(page.getByText(t('judging.turnedDown'))).toBeVisible();
    await button(page, 'recalculate.act').tap();
    await expect(page.locator(':focus')).toHaveText(t('workoutStatus.proposed'));
    expect((await read<Schemas['Workout']>(page, `/workouts/${id}`)).status).toBe('proposed');
  });
}

test('automatic mode that was turned on elsewhere is found out before anything is sent', async ({
  page,
}) => {
  await begin(page, 'has-the-mode-changed');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await open(page, `/workouts/${id}`);
  await expect(page.getByText(t('judging.asks'))).toBeVisible();
  await setDirectly(page, { automatic: true });
  const sent = await count(page, RECALCULATE, (route) => route.continue());
  await button(page, 'recalculate.act').tap();
  await expect(alert(page)).toHaveText(t('judging.modeChanged'));
  await expect(page.getByText(t('judging.automatic'))).toBeVisible();
  expect(sent).toEqual([]);
});

test('while the settings cannot be read, recalculating says the cautious thing', async ({
  page,
}) => {
  await begin(page, 'reads-no-settings');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await page.route('/api/v1/settings', (route) =>
    route.fulfill({ status: 429, json: { detail: 'Later.', codes: ['rate_limited'], fields: {} } }),
  );
  await open(page, `/workouts/${id}`);
  await expect(page.getByText(t('judging.unknown'))).toBeVisible();
  await button(page, 'recalculate.act').tap();
  await expect(button(page, 'recalculate.confirm')).toBeVisible();
});

test('the button comes only when the settings are known, so that it does not move', async ({
  page,
}) => {
  await begin(page, 'waits-for-settings');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route('/api/v1/settings', async (route) => {
    await held;
    await route.continue();
  });
  await open(page, `/workouts/${id}`);
  await expect(page.getByText(t('settings.loading'))).toBeVisible();
  await expect(button(page, 'recalculate.act')).toHaveCount(0);
  release();
  await expect(button(page, 'recalculate.act')).toBeEnabled();
});

test('the home page says what became of the workout when an acceptance ends there', async ({
  page,
}) => {
  await begin(page, 'accepts-and-goes-home');
  const { proposal_id } = await simulate(page, 'squat', 'as_planned');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await count(page, '**/accept', async (route) => {
    await held;
    await route.continue();
  });
  await open(page, `/proposals/${proposal_id}`);
  await button(page, 'accept.accept').tap();
  await button(page, 'accept.confirm').tap();
  await page.getByRole('link', { name: t('proposal.homeLink') }).tap();
  await expect(page.getByText(/^Simulated, Squat, .*waits for your decision/)).toBeVisible();
  release();
  await expect(page.getByText(/^Simulated, Squat, .*the change was made/)).toBeVisible();
});

test('looking at what would happen changes nothing', async ({ page }) => {
  await begin(page, 'only-looks');
  const { id, proposal_id } = await train(page, { lift: 'Squat', logged: 'missed_reps' });
  await reject(page, proposal_id);
  const everything = async () => [
    await read(page, '/program'),
    await read(page, '/proposals'),
    await read(page, '/changes'),
    await read(page, '/workouts'),
    await readHevy(page),
  ];
  const before = await everything();
  await open(page, `/workouts/${id}`);
  await expect(page.getByText(t('dryRun.does'))).toBeVisible();
  const answered = page.waitForResponse('/api/v1/dry-runs');
  await button(page, 'dryRun.act').tap();
  const { effect }: Schemas['DryRun'] = await (await answered).json();
  await expect(page.getByText(t('dryRun.moves'))).toBeVisible();
  await expectEffect(page, effect);
  expect(await everything()).toEqual(before);
});

test('a look at a workout that would be held says why', async ({ page }) => {
  await begin(page, 'looks-at-a-held-one');
  const { id } = await train(page, { lift: 'Squat', logged: 'too_light' });
  await open(page, `/workouts/${id}`);
  await button(page, 'dryRun.act').tap();
  const reason = t('held.off_plan');
  await expect(page.getByText(t('dryRun.holds', { reason }))).toBeVisible();
  // It says nothing any more once the workout was judged, also with the same result.
  await button(page, 'recalculate.act').tap();
  await expect(page.getByText(/^Judged again, /)).toBeVisible();
  await expect(page.getByText(t('dryRun.holds', { reason }))).toHaveCount(0);
});

test('a workout judged again with the same result says that it was judged', async ({ page }) => {
  await begin(page, 'judges-the-same');
  const { id } = await train(page, { lift: 'Squat', logged: 'too_light' });
  await open(page, `/workouts/${id}`);
  await button(page, 'recalculate.act').tap();
  await expect(page.getByText(/^Judged again, /)).toBeVisible();
  await expect(page.getByRole('group', { name: t('recalculate.act') })).toBeFocused();
});

test('recalculating without an answer reads the workout again and sends nothing twice', async ({
  page,
}) => {
  await begin(page, 'loses-a-recalculation');
  const { id, proposal_id } = await train(page, { lift: 'Squat' });
  await reject(page, proposal_id);
  await open(page, `/workouts/${id}`);
  const sent = await count(page, RECALCULATE, async (route) => {
    await route.fetch();
    await route.abort();
  });
  await button(page, 'recalculate.act').tap();
  await expect(alert(page)).toHaveText(t('workout.lost'));
  await expect(page.getByText(t('workoutStatus.proposed'))).toBeVisible();
  expect(sent).toHaveLength(1);
});

test('Hevy that is silent, lets nobody in or refuses says so, each in its own way', async ({
  page,
}) => {
  await begin(page, 'cannot-be-judged');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await open(page, `/workouts/${id}`);
  const again = button(page, 'recalculate.act');
  await moveHevy(page, { reads: 'silent' });
  await again.tap();
  await expect(alert(page)).toContainText('Hevy cannot be reached.');
  await expect(page.getByRole('note')).toHaveText(/not every main set/);
  await moveHevy(page, { reads: 'signed_out' });
  await again.tap();
  await expect(alert(page)).toHaveText('Hevy no longer lets Ninety in. Sign in again.');
  await expect(button(page, 'signIn.continue')).toBeEnabled();
  const detail = 'Too many requests. Try again in a minute.';
  await page.route(RECALCULATE, (route) =>
    route.fulfill({ status: 429, json: { detail, codes: ['rate_limited'], fields: {} } }),
  );
  await again.tap();
  await expect(alert(page)).toHaveText(detail);
  await page.unroute(RECALCULATE);
  await moveHevy(page, { reads: 'refuses' });
  await again.tap();
  await expect(page.locator(':focus')).toHaveText(t('workoutStatus.failed'));
  await expect(alert(page)).toHaveCount(0);
});

test('leaving while it is judged drops nothing, and nothing else can be asked', async ({
  page,
}) => {
  await begin(page, 'leaves-while-judging');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await open(page, `/workouts/${id}`);
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const sent = await count(page, RECALCULATE, async (route) => {
    await held;
    await route.continue();
  });
  await button(page, 'recalculate.act').tap();
  await expect(page.getByText(t('recalculate.pending'))).toBeVisible();
  await page.getByRole('link', { name: t('workout.listLink') }).tap();
  await page.getByRole('link', { name: /^From Hevy, Squat, / }).tap();
  await expect(page.getByText(t('recalculate.pending'))).toBeVisible();
  for (const key of ['recalculate.act', 'dryRun.act', 'count.act'] as const)
    await expect(button(page, key)).toBeDisabled();
  release();
  await expect(page.getByText(/^Judged again, /)).toBeVisible();
  expect(sent).toHaveLength(1);
});

test('the actions are those the API opens, and a workout that waits is not a failed one', async ({
  page,
}) => {
  await begin(page, 'follows-the-flags');
  const real = await train(page, { lift: 'Squat', logged: 'one_set' });
  const answer = { can_count: false, can_recalculate: false, status: 'queued', held: null };
  await page.route(`/api/v1/workouts/${real.id}`, (route) =>
    route.fulfill({ json: { ...real, ...answer, started_at: null, verdicts: [] } }),
  );
  await open(page, `/workouts/${real.id}`);
  await expect(page.getByRole('note')).toHaveText(t('workoutStatus.queued'));
  await expect(page.getByText('From Hevy, not read from Hevy yet')).toBeVisible();
  for (const key of ['recalculate.act', 'dryRun.act', 'count.act'] as const)
    await expect(button(page, key)).toHaveCount(0);
});

test('older workouts are read a page at a time', async ({ page }) => {
  await begin(page, 'has-many-workouts');
  for (let made = 0; made < 21; made += 1) await simulate(page, 'squat', 'partial');
  await open(page, '/workouts');
  const rows = page.getByRole('link', { name: /^Simulated, / });
  await expect(rows).toHaveCount(20);
  await button(page, 'workouts.more').tap();
  await expect(rows).toHaveCount(21);
  await expect(button(page, 'workouts.more')).toHaveCount(0);
});

test("another account's workout is not found", async ({ page, openScreen }) => {
  await begin(page, 'owns-a-workout');
  const { id } = await simulate(page, 'squat', 'partial');
  const other = await openScreen(390, 844);
  await signIn(other, 'owns-no-workout');
  await other.goto(`/workouts/${id}`);
  await expect(other.getByRole('heading', { level: 1 })).toHaveText(t('workout.notFound'));
});

for (const width of [390, 1280]) {
  test(`the workouts fit ${width} pixels, with controls that can be hit`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await begin(page, `measures-workouts-${width}`);
    const { id } = await train(page, { lift: 'Squat', freely: true });
    await setDirectly(page, { automatic: true });
    for (const [path, key] of [
      ['/workouts', 'simulate.act'],
      [`/workouts/${id}`, 'recalculate.act'],
    ] as const) {
      await open(page, path);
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
