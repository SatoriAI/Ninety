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
import { comeBack } from '../../../browser-tests/comeBack';
import { expectEffect } from '../../../browser-tests/expectEffect';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

type Schemas = components['schemas'];

const RECALCULATE = '/api/v1/recalculations';
const SIMULATE = '/api/v1/demo/workouts';
const SETTINGS = '/api/v1/settings';

const button = (page: Page, key: MessageKey) =>
  page.getByRole('button', { name: t(key), exact: true });
/** Presses like a person: right after another press it would be taken for the rest of that one. */
async function act(page: Page, key: MessageKey) {
  await page.waitForTimeout(500);
  await button(page, key).tap();
}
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
  for (const key of ['simulate.does', 'simulate.real'] as const)
    await expect(page.getByText(t(key))).toBeVisible();
  const form = page.getByRole('group', { name: t('simulate.heading') });
  for (const key of ['judging.means', 'judging.off'] as const)
    await expect(form.getByText(t(key))).toBeVisible();

  for (const [lift, result, says, verdict] of [
    ['Squat', 'as_planned', t('workoutStatus.proposed'), 'Squat: week completed'],
    ['Deadlift', 'missed_reps', t('workoutStatus.proposed'), /^Deadlift: week completed with/],
    ['Bench press', 'partial', /^It moved no lift: not every main set/, /2 of 3 main sets/],
  ] as const) {
    await option(page, lift).tap();
    await option(page, t(`simulatedResult.${result}`)).tap();
    await act(page, 'simulate.act');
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
  await page.getByRole('link', { name: t('workout.proposalLink') }).tap();
  await expect(button(page, 'accept.accept')).toBeEnabled();
  const id = page.url().split('/').at(-1) ?? '';
  await acceptDirectly(page, id);
  await page.goto('/workouts');
  await rows.nth(2).tap();
  await expect(page.getByRole('note')).toHaveText(t('workoutStatus.counted'));
  await page.getByRole('link', { name: t('workout.changeLink') }).tap();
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
  const form = page.getByRole('group', { name: t('simulate.heading') });
  await expect(form.getByText(t('judging.on'))).toBeVisible();
  const sent = await count(page, SIMULATE, (route) => route.continue());
  await option(page, 'Squat').tap();
  await act(page, 'simulate.act');
  expect(sent).toEqual([]);
  await button(page, 'simulate.confirm').tap();
  await expect(page.getByRole('note')).toHaveText(t('workoutStatus.counted'));
  expect(sent).toEqual([{ track: 'squat', result: 'as_planned' }]);
  expect(await readHevy(page)).not.toEqual(held);
  await page.getByRole('link', { name: t('workout.changeLink') }).tap();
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
  await act(page, 'simulate.act');
  await expect(alert(page)).toHaveText(t('simulate.lost'));
  await expect(page.getByText(t('judging.unsure'))).toBeVisible();
  await expect(page.getByRole('link', { name: /^Simulated, / })).toHaveCount(1);
  expect(sent).toHaveLength(1);

  // Sending it again would make another one, so that is never called safe.
  await page.route('/api/v1/workouts?**', (route) => route.abort());
  await page.route('/api/v1/workouts', (route) => route.abort());
  await act(page, 'simulate.act');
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
  await act(page, 'count.act');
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
  await act(page, 'count.act');
  await expect(alert(page)).toHaveText(t('count.noLift'));
  expect(sent).toEqual([]);
  await option(page, 'Deadlift').tap();
  await expect(alert(page)).toHaveCount(0);
  await act(page, 'count.act');
  await expect(page).toHaveURL(/\/proposals\/\d+$/);
  expect(sent).toEqual([{ track: 'deadlift', outcome: 'complete' }]);
});

test('counting for a lift that a proposal holds leads to that proposal', async ({ page }) => {
  await begin(page, 'counts-what-is-held');
  const { id } = await train(page, { lift: 'Squat', freely: true });
  await open(page, `/workouts/${id}`);
  await expect(button(page, 'count.act')).toBeEnabled();
  const { id: waiting } = await proposeSkip(page, 'squat');
  await option(page, 'Squat').tap();
  await act(page, 'count.act');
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
  await act(page, 'count.act');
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
  await expect(page.getByText(t('judging.off'))).toBeVisible();
  await act(page, 'recalculate.act');
  await expect(page.locator(':focus')).toHaveText(t('workoutStatus.proposed'));
  await expect(page.getByText(/^Judged again, /)).toBeVisible();
  await expect(page.getByRole('link', { name: t('workout.proposalLink') })).toBeVisible();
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
  await expect(page.getByText(t('judging.on'))).toBeVisible();
  const sent = await count(page, RECALCULATE, (route) => route.continue());
  await act(page, 'recalculate.act');
  expect(sent).toEqual([]);
  await button(page, 'recalculate.confirm').tap();
  await expect(page.locator(':focus')).toHaveText(t('workoutStatus.counted'));
  expect(sent).toEqual([{ workout_id: id }]);
  await page.getByRole('link', { name: t('workout.changeLink') }).tap();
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
    await act(page, 'recalculate.act');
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
  await expect(page.getByText(t('judging.off'))).toBeVisible();
  await setDirectly(page, { automatic: true });
  const sent = await count(page, RECALCULATE, (route) => route.continue());
  await act(page, 'recalculate.act');
  await expect(alert(page)).toHaveText(t('judging.modeChanged'));
  await expect(page.getByText(t('judging.notSent'))).toBeVisible();
  await expect(page.getByText(t('judging.turnedOn'), { exact: true })).toBeVisible();
  await expect(page.getByRole('group', { name: t('recalculate.heading') })).toBeFocused();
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
  await act(page, 'recalculate.act');
  await expect(button(page, 'recalculate.confirm')).toBeVisible();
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
  await act(page, 'dryRun.act');
  const { effect }: Schemas['DryRun'] = await (await answered).json();
  await expect(
    page.getByText(/^Looked at on 2.*it would have led to the proposal below/),
  ).toBeVisible();
  await expect(page.getByRole('group', { name: t('dryRun.heading') })).toBeFocused();
  await expectEffect(page, effect);
  expect(await everything()).toEqual(before);
});

test('a look at a workout that would be held says why', async ({ page }) => {
  await begin(page, 'looks-at-a-held-one');
  const { id } = await train(page, { lift: 'Squat', logged: 'too_light' });
  await open(page, `/workouts/${id}`);
  await act(page, 'dryRun.act');
  const looked = page.getByText(/^Looked at on .*moved no lift, because the weights were not/);
  await expect(looked).toBeVisible();
  // Nothing was done, so nothing says that it was.
  await expect(page.getByRole('heading', { name: t('effect.wouldDo') })).toBeVisible();
  await expect(page.getByRole('heading', { name: t('effect.verdicts') })).toHaveCount(0);
  await act(page, 'recalculate.act');
  await expect(page.getByText(/^Judged again, /)).toBeVisible();
  await expect(page.getByText(t('recalculate.same'))).toBeVisible();
  await expect(page.getByRole('group', { name: t('recalculate.heading') })).toBeFocused();
  // Nothing it rested on is different, and it says when it was.
  await expect(looked).toBeVisible();
});

test('a look that is asked for is answered, whatever is being read', async ({ page }) => {
  await begin(page, 'looks-while-reading');
  const { id } = await train(page, { lift: 'Squat', logged: 'too_light' });
  const looked = page.getByText(/^Looked at on /);

  // The settings cannot be read, and then they can.
  await page.route('/api/v1/settings', refuse);
  await open(page, `/workouts/${id}`);
  await act(page, 'dryRun.act');
  await expect(looked).toBeVisible();
  await page.unroute('/api/v1/settings');
  await comeBack(page, SETTINGS);
  await expect(page.getByText(t('judging.off'))).toBeVisible();
  await expect(looked).toBeVisible();

  // Everything is being read again while it is asked, and nothing differs.
  await page.getByRole('link', { name: t('workout.listLink') }).tap();
  const reads = ['/api/v1/settings', '/api/v1/program', `/api/v1/workouts/${id}`];
  const releases = await Promise.all(reads.map((path) => holdBack(page, path)));
  await page.getByRole('link', { name: /^From Hevy, Squat, / }).tap();
  const answered = page.waitForResponse('/api/v1/dry-runs');
  await act(page, 'dryRun.act');
  await answered;
  for (const release of releases) release();
  await page.waitForTimeout(300);
  await expect(looked).toBeVisible();
  await expect(page.getByText(t('dryRun.changed'))).toHaveCount(0);
});

test('a look whose ground has changed says so instead, and can be asked again', async ({
  page,
}) => {
  await begin(page, 'looks-and-it-changes');
  const { id } = await train(page, { lift: 'Squat' });
  await setDirectly(page, { paused: true });
  const other = await train(page, { lift: 'Bench', logged: 'too_light' });
  await setDirectly(page, { paused: false });
  expect(other.held).toBe('paused');
  await open(page, `/workouts/${other.id}`);
  await act(page, 'dryRun.act');
  const looked = page.getByText(/^Looked at on /);
  await expect(looked).toBeVisible();
  // Another lift moves, and the program is not what it was.
  await acceptDirectly(
    page,
    (await read<Schemas['Workout']>(page, `/workouts/${id}`)).proposal_id ?? '',
  );
  await comeBack(page, '/api/v1/program');
  await expect(page.getByText(t('dryRun.changed'))).toBeVisible();
  await expect(looked).toHaveCount(0);
  await act(page, 'dryRun.act');
  await expect(looked).toBeVisible();
  // Ninety is paused, so there is no button to look again with.
  await setDirectly(page, { paused: true });
  await comeBack(page, SETTINGS, `/api/v1/workouts/${other.id}`);
  await expect(page.getByText(t('workout.pausedNow'))).toBeVisible();
  await expect(page.getByText(t('dryRun.changedForGood'), { exact: true })).toBeVisible();
  await expect(button(page, 'dryRun.act')).toHaveCount(0);
});

test('a look stays when only switches change that it does not rest on', async ({ page }) => {
  await begin(page, 'looks-and-switches');
  const { id } = await train(page, { lift: 'Squat', logged: 'too_light' });
  await open(page, `/workouts/${id}`);
  await act(page, 'dryRun.act');
  const looked = page.getByText(/^Looked at on /);
  await expect(looked).toBeVisible();
  await setDirectly(page, { mcp_writes: true });
  await comeBack(page, SETTINGS);
  await setDirectly(page, { automatic: true });
  await comeBack(page, SETTINGS);
  await expect(page.getByText(t('judging.turnedOn'), { exact: true })).toBeVisible();
  await expect(looked).toBeVisible();
  await expect(page.getByText(t('dryRun.changed'))).toHaveCount(0);
});

test('a workout that cannot be counted is never offered a form, and keeps its look', async ({
  page,
}) => {
  await begin(page, 'cannot-be-counted');
  const { id, proposal_id } = await train(page, { lift: 'Squat' });
  await reject(page, proposal_id);
  await open(page, `/workouts/${id}`);
  await moveHevy(page, { reads: 'silent' });
  await act(page, 'recalculate.act');
  await expect(alert(page)).toContainText('Hevy cannot be reached.');
  await page.getByRole('link', { name: t('workout.listLink') }).tap();
  await page.getByRole('link', { name: /^From Hevy, Squat, / }).tap();
  // The failure is still said, and a program that cannot be read makes no difference either.
  await expect(alert(page)).toContainText('Hevy cannot be reached.');
  const expectLookAlone = async () => {
    await expect(button(page, 'dryRun.act')).toBeEnabled();
    await expect(page.getByRole('heading', { name: t('count.heading') })).toHaveCount(0);
    for (const key of ['count.show', 'count.readAgain'] as const)
      await expect(button(page, key)).toHaveCount(0);
  };
  await expectLookAlone();
  await page.route('/api/v1/program', refuse);
  await page.reload();
  await expectLookAlone();
});

test('a look is answered also when nothing is left to do with the workout', async ({ page }) => {
  await begin(page, 'looks-too-late');
  await setDirectly(page, { paused: true });
  const { id } = await train(page, { lift: 'Squat' });
  await setDirectly(page, { paused: false });
  await open(page, `/workouts/${id}`);
  const release = await holdBack(page, '/api/v1/dry-runs');
  await act(page, 'dryRun.act');
  await askAsAccount(page, 'POST', '/recalculations', { workout_id: id });
  await comeBack(page, `/api/v1/workouts/${id}`);
  await expect(page.getByText(t('workoutStatus.proposed'))).toBeVisible();
  release();
  await expect(page.getByText(t('dryRun.changedForGood'))).toBeVisible();
});

test('a look that could not be made says so', async ({ page }) => {
  await begin(page, 'cannot-look');
  const { id } = await train(page, { lift: 'Squat', logged: 'too_light' });
  await open(page, `/workouts/${id}`);
  await moveHevy(page, { reads: 'silent' });
  await act(page, 'dryRun.act');
  await expect(alert(page)).toHaveText(/^Ninety could not look\. Hevy cannot be reached\./);
  await page.route('/api/v1/dry-runs', (route) => route.abort());
  await act(page, 'dryRun.act');
  await expect(alert(page)).toHaveText(t('dryRun.failed', { reason: t('error.unreachable') }));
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
  await act(page, 'recalculate.act');
  await expect(alert(page)).toHaveText(t('workout.lost'));
  await expect(page.getByText(t('workoutStatus.proposed'))).toBeVisible();
  expect(sent).toHaveLength(1);
});

test('when the workout cannot be read either, nobody says how it stands', async ({ page }) => {
  await begin(page, 'judges-offline');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await open(page, `/workouts/${id}`);
  await count(page, RECALCULATE, async (route) => {
    await page.route(`/api/v1/workouts/${id}`, (reading) => reading.abort());
    await route.abort();
  });
  await act(page, 'recalculate.act');
  await expect(alert(page).filter({ hasText: t('write.lostUnread') })).toBeVisible();
  await expect(page.getByText(t('judging.unsure'))).toBeVisible();
  await expect(page.getByText(t('judging.failed'))).toHaveCount(0);
});

test('Hevy that is silent, lets nobody in or refuses says so, each in its own way', async ({
  page,
}) => {
  await begin(page, 'cannot-be-judged');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await open(page, `/workouts/${id}`);
  await moveHevy(page, { reads: 'silent' });
  await act(page, 'recalculate.act');
  await expect(alert(page)).toContainText('Hevy cannot be reached.');
  await expect(page.getByRole('note')).toHaveText(/not every main set/);
  await moveHevy(page, { reads: 'signed_out' });
  await act(page, 'recalculate.act');
  await expect(alert(page)).toHaveText('Hevy no longer lets Ninety in. Sign in again.');
  await expect(button(page, 'signIn.continue')).toBeEnabled();
  const detail = 'Too many requests. Try again in a minute.';
  await page.route(RECALCULATE, (route) =>
    route.fulfill({ status: 429, json: { detail, codes: ['rate_limited'], fields: {} } }),
  );
  await act(page, 'recalculate.act');
  await expect(alert(page)).toHaveText(detail);
  await page.unroute(RECALCULATE);
  await moveHevy(page, { reads: 'refuses' });
  await act(page, 'recalculate.act');
  await expect(page.locator(':focus')).toHaveText(t('workoutStatus.failed'));
  await expect(alert(page)).toHaveCount(0);
  await expect(page.getByText(/^Judged again/)).toHaveCount(0);
  await expect(page.getByText(t('workout.differs'), { exact: true })).toBeVisible();
  // And again, now that it was failed before.
  await button(page, 'workout.showActions').tap();
  await expect(page.getByText(t('recalculate.same'))).toHaveCount(0);
  await act(page, 'recalculate.act');
  await expect(page.getByText(t('recalculate.same'))).toBeVisible();
  await expect(page.getByText(/^Judged again/)).toHaveCount(0);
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
  await act(page, 'recalculate.act');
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

/** Holds back the answers to reads at an address until `release`. */
async function holdBack(page: Page, path: string) {
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route(path, async (route) => {
    await held;
    await route.fallback();
  });
  return release;
}

const refuse = (route: Route) =>
  route.fulfill({ status: 429, json: { detail: 'Later.', codes: ['rate_limited'], fields: {} } });

const SENDERS = [
  'recalculate.act',
  'recalculate.keep',
  'recalculate.confirm',
  'count.act',
  'dryRun.act',
  'simulate.act',
  'simulate.keep',
  'simulate.confirm',
  'newWorkouts.act',
  'newWorkouts.keep',
  'newWorkouts.confirm',
] as const;
const senders = (page: Page) =>
  page.getByRole('button', { name: new RegExp(`^(${SENDERS.map((key) => t(key)).join('|')})$`) });

/** Where every control that sends stands on the page, however far that is scrolled. */
async function places(page: Page) {
  await expect(senders(page).first()).toBeVisible();
  return senders(page).evaluateAll((every) => {
    const top = document.querySelector('h1, [role="heading"]')?.getBoundingClientRect().y ?? NaN;
    return every.map((one) => {
      const { x, y, width, height } = one.getBoundingClientRect();
      return { x, y: y - top, width, height };
    });
  });
}

for (const width of [390, 1280]) {
  const begun = async (page: Page, user: string) => {
    await page.setViewportSize({ width, height: 844 });
    await begin(page, `${user}-${width}`);
  };

  test(`${width} px: settings read again after a failure keep the second step and the focus`, async ({
    page,
  }) => {
    await begun(page, 'reads-settings-again');
    const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
    for (const [where, name] of [
      [`/workouts/${id}`, 'recalculate'],
      ['/workouts', 'simulate'],
      ['/workouts', 'newWorkouts'],
    ] as const) {
      await page.route('/api/v1/settings', refuse);
      await page.goto(where);
      const form = page.getByRole('group', { name: t(`${name}.heading`) });
      await expect(form.getByText(t('judging.unknown'))).toBeVisible();
      await button(page, `${name}.act`).tap();
      await expect(page.getByText(t('twoSteps.ready'))).toBeVisible();
      const steps = page.getByRole('group', { name: t(`${name}.step`) });
      await expect(steps).toBeFocused();
      const stood = await places(page);
      await page.unroute('/api/v1/settings');
      const release = await holdBack(page, '/api/v1/settings');
      const isBack = comeBack(page, SETTINGS);
      await page.waitForTimeout(300);
      expect(await places(page)).toEqual(stood);
      release();
      await isBack;
      await expect(form.getByText(t('judging.off'))).toBeVisible();
      await expect(button(page, `${name}.confirm`)).toBeEnabled();
      await expect(steps).toBeFocused();
      expect(await places(page)).toEqual(stood);
      await page.unroute('/api/v1/settings');
    }
  });

  test(`${width} px: automatic mode turned on elsewhere makes two steps of one, in its place`, async ({
    page,
  }) => {
    await begun(page, 'gets-a-second-step');
    const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
    await open(page, `/workouts/${id}`);
    await button(page, 'recalculate.act').focus();
    const stood = await places(page);
    await setDirectly(page, { automatic: true, paused: true });
    // Paused would take the action away, and that is another test.
    await setDirectly(page, { paused: false });
    await comeBack(page, SETTINGS);
    await expect(page.getByText(t('judging.turnedOn'), { exact: true })).toBeVisible();
    expect(await places(page)).toEqual(stood);
    await expect(page.getByRole('group', { name: t('recalculate.heading') })).toBeFocused();
    const sent = await count(page, RECALCULATE, (route) => route.continue());
    await act(page, 'recalculate.act');
    await expect(button(page, 'recalculate.confirm')).toBeVisible();
    expect(sent).toEqual([]);
  });

  test(`${width} px: an answer moves no action, and one that changes the workout takes them away`, async ({
    page,
  }) => {
    await begun(page, 'answers-in-place');
    const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
    await open(page, `/workouts/${id}`);
    const stood = await places(page);
    for (const [key, path] of [
      ['recalculate.act', RECALCULATE],
      ['dryRun.act', '/api/v1/dry-runs'],
    ] as const) {
      const release = await holdBack(page, path);
      await page.waitForTimeout(500);
      await button(page, key).evaluate((element: HTMLElement) => element.click());
      await expect(button(page, key)).toBeDisabled();
      expect(await places(page)).toEqual(stood);
      release();
      await expect(button(page, key)).toBeEnabled();
      expect(await places(page)).toEqual(stood);
      await page.unroute(path);
    }
    await expect(page.getByText(/^Looked at on /)).toBeVisible();
    await setDirectly(page, { paused: true });
    await comeBack(page, SETTINGS, `/api/v1/workouts/${id}`);
    await expect(page.getByText(t('workout.pausedNow'))).toBeVisible();
    await expect(page.getByText(t('workout.differs'), { exact: true })).toHaveCount(0);
    await expect(senders(page)).toHaveCount(0);
    await button(page, 'workout.showActions').tap();
    await expect(button(page, 'count.act')).toBeEnabled();
    await expect(button(page, 'recalculate.act')).toHaveCount(0);
    await expect(page.getByText(t('workouts.paused'))).toBeVisible();
    // A proposal for the lift changes what can be done, and neither the workout nor the settings.
    await setDirectly(page, { paused: false });
    await page.reload();
    await expect(button(page, 'count.act')).toBeEnabled();
    await proposeSkip(page, 'squat');
    await comeBack(page, `/api/v1/workouts/${id}`);
    await expect(page.getByText(t('workout.actionsDiffer'))).toBeVisible();
    await expect(page.getByText(t('workout.differs'), { exact: true })).toHaveCount(0);
  });
}

test('a count that is refused keeps the form, its place and the focus', async ({ page }) => {
  await begin(page, 'is-refused-a-count');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await open(page, `/workouts/${id}`);
  const stood = await places(page);
  await page.route('**/count', refuse);
  await act(page, 'count.act');
  await expect(alert(page)).toHaveText('Later.');
  await expect(page.getByText(t('judging.failed'))).toBeVisible();
  await expect(page.getByRole('group', { name: t('count.heading') })).toBeFocused();
  expect(await places(page)).toEqual(stood);
});

test('neither a pause nor a demo that comes later puts anything above the list', async ({
  page,
}) => {
  await begin(page, 'changes-elsewhere');
  await simulate(page, 'squat', 'partial');
  await open(page, '/workouts');
  const stood = await places(page);
  await setDirectly(page, { paused: true });
  await comeBack(page, SETTINGS);
  await page.waitForTimeout(300);
  expect(await places(page)).toEqual(stood);
  await expect(page.getByText(t('workouts.paused'))).toHaveCount(0);

  const program = await read<Schemas['Program']>(page, '/program');
  await page.route('/api/v1/program', (route) =>
    route.fulfill({ json: { ...program, demo: false } }),
  );
  await page.reload();
  await expect(page.getByRole('link', { name: /^Simulated, / })).toBeVisible();
  await page.unroute('/api/v1/program');
  await comeBack(page, '/api/v1/program');
  await page.waitForTimeout(300);
  await expect(senders(page)).toHaveText([t('newWorkouts.act')]);
});

test('three presses at once on three actions send one request', async ({ page }) => {
  await begin(page, 'presses-everything');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await open(page, `/workouts/${id}`);
  await expect(button(page, 'dryRun.act')).toBeEnabled();
  const sent: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST') sent.push(new URL(request.url()).pathname);
  });
  await page.evaluate(
    (names) => {
      for (const name of names)
        [...document.querySelectorAll('button')].find((one) => one.textContent === name)?.click();
    },
    [t('dryRun.act'), t('count.act'), t('recalculate.act')],
  );
  await expect(page.getByText(/^Looked at on /)).toBeVisible();
  expect(sent).toEqual(['/api/v1/dry-runs']);
});

test('a paused account reads why nothing is judged, and can still count by hand', async ({
  page,
}) => {
  await begin(page, 'is-paused');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  for (const paused of [false, true]) {
    await setDirectly(page, { paused });
    for (const path of ['/workouts', `/workouts/${id}`]) {
      await page.goto(path);
      await expect(senders(page).first()).toBeVisible();
      await expect(page.getByText(t('workouts.paused'))).toHaveCount(paused ? 1 : 0);
    }
  }
  await expect(button(page, 'recalculate.act')).toHaveCount(0);
  await expect(button(page, 'count.act')).toBeEnabled();
});

test('with automatic mode on, the wait says that it can be long, in the line that is kept', async ({
  page,
}) => {
  await begin(page, 'waits-for-hevy');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await setDirectly(page, { automatic: true });
  await open(page, `/workouts/${id}`);
  const release = await holdBack(page, RECALCULATE);
  await act(page, 'recalculate.act');
  await button(page, 'recalculate.confirm').tap();
  const line = page.getByText(t('judging.long'));
  await expect(line).toBeVisible();
  const stood = await places(page);
  release();
  await expect(line).toHaveCount(0);
  await expect(button(page, 'recalculate.confirm')).toBeEnabled();
  expect(await places(page)).toEqual(stood);
});

test('a program that cannot be read is said where the form would be, and can be read again', async ({
  page,
}) => {
  await begin(page, 'has-no-lifts-to-choose');
  const { id } = await train(page, { lift: 'Squat', freely: true });
  await page.route('/api/v1/program', refuse);
  await open(page, `/workouts/${id}`);
  await expect(page.getByText(t('count.unread'))).toBeVisible();
  await expect(button(page, 'recalculate.act')).toBeEnabled();
  for (const key of ['count.act', 'dryRun.act'] as const)
    await expect(button(page, key)).toHaveCount(0);

  // A failure has a button below, so the form does not come over it by itself.
  await moveHevy(page, { reads: 'signed_out' });
  await act(page, 'recalculate.act');
  await expect(button(page, 'signIn.continue')).toBeVisible();
  await page.unroute('/api/v1/program');
  await button(page, 'count.readAgain').tap();
  await expect(page.getByText(t('count.read'))).toBeVisible();
  await expect(button(page, 'count.act')).toHaveCount(0);
  await button(page, 'count.show').tap();
  await expect(option(page, 'Deadlift')).toBeVisible();
  await expect(button(page, 'count.act')).toBeEnabled();
  await expect(button(page, 'dryRun.act')).toBeEnabled();
});

test('settings that cannot be read again are not taken for the old ones', async ({ page }) => {
  await begin(page, 'loses-the-settings');
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await open(page, `/workouts/${id}`);
  await expect(page.getByText(t('judging.off'))).toBeVisible();
  await page.route('/api/v1/settings', (route) =>
    route.fulfill({ status: 429, json: { detail: 'Later.', codes: ['rate_limited'], fields: {} } }),
  );
  await comeBack(page, SETTINGS);
  await expect(page.getByText(t('judging.unknown'))).toBeVisible();
  await page.unroute('/api/v1/settings');
  await comeBack(page, SETTINGS);
  await expect(page.getByText(t('judging.off'))).toBeVisible();
  // Without a connection a read does not even begin.
  await page.context().setOffline(true);
  await page.evaluate(() => void window.dispatchEvent(new Event('visibilitychange')));
  await expect(page.getByText(t('judging.unknown'))).toBeVisible();
  await page.context().setOffline(false);
});

for (const [hand, press] of [
  ['mouse', (page: Page, x: number, y: number) => page.mouse.click(x, y)],
  ['touch', (page: Page, x: number, y: number) => page.touchscreen.tap(x, y)],
] as const) {
  test(`a double press by ${hand} on a row or a link sends nothing on the screen it opens`, async ({
    page,
  }) => {
    test.setTimeout(60_000);
    // Tall, so that every button can lie under the hand without scrolling.
    await page.setViewportSize({ width: 390, height: 2600 });
    await page.clock.install();
    await begin(page, `opens-in-a-hurry-by-${hand}`);
    const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
    const sent: string[] = [];
    page.on('request', (request) => {
      if (request.method() === 'POST') sent.push(request.url());
    });
    for (const [from, link, to, key] of [
      ['/workouts', /^From Hevy, Squat, /, `/workouts/${id}`, 'recalculate.act'],
      ['/workouts', /^From Hevy, Squat, /, `/workouts/${id}`, 'count.act'],
      ['/workouts', /^From Hevy, Squat, /, `/workouts/${id}`, 'dryRun.act'],
      ['/', /^All workouts$/, '/workouts', 'simulate.act'],
      ['/', /^All workouts$/, '/workouts', 'newWorkouts.act'],
    ] as const) {
      await test.step(key, async () => {
        await page.goto(to);
        await expect(button(page, key)).toBeEnabled();
        const box = await button(page, key).boundingBox();
        if (!box) throw new Error('There is nothing to press.');
        const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
        await page.goto(from);
        // What is still being read would move the row away again.
        await page.waitForLoadState('networkidle');
        const row = page.getByRole('link', { name: link });
        await expect(row).toBeVisible();
        await row.evaluate(
          (element, at) => {
            const { left, top, width, height } = element.getBoundingClientRect();
            element.style.position = 'relative';
            element.style.zIndex = '1';
            element.style.transform = `translate(${at.x - left - width / 2}px, ${at.y - top - height / 2}px)`;
          },
          { x, y },
        );
        await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
        await press(page, x, y);
        // Reading takes as long as it takes, but for the page it is 400 ms at most.
        for (let step = 0; step < 40 && !(await button(page, key).isVisible()); step += 1) {
          await page.waitForTimeout(100);
          await page.clock.runFor(10);
        }
        await expect(button(page, key)).toBeEnabled();
        await press(page, x, y);
        await expect(page.getByText(t('judging.ignored'))).toBeVisible();
        await page.clock.resume();
        await page.waitForTimeout(150);
        expect(sent).toEqual([]);
      });
    }
  });
}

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
      ['/workouts', 'newWorkouts.act'],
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
