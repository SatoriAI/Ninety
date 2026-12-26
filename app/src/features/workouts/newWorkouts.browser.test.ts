import { expect, type Page, type Route } from '@playwright/test';

import { t, type MessageKey } from '@/i18n/t';

import {
  moveHevy,
  readHevy,
  setDirectly,
  startProgram,
  train,
  trainUnseen,
} from '../../../browser-tests/asAccount';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

const LOOK = '/api/v1/recalculations';
const NOTHING = /^Nothing new, .+\.$/;

const button = (page: Page, key: MessageKey) =>
  page.getByRole('button', { name: t(key), exact: true });
const alert = (page: Page) => page.getByRole('alert');
const form = (page: Page) => page.getByRole('group', { name: t('newWorkouts.heading') });
/** What the answer says of each workout. The list below it holds links. */
const found = (page: Page) =>
  page.getByRole('group', { name: t('newWorkouts.foundHeading') }).getByText(/^From Hevy, /);
const rows = (page: Page) => page.getByRole('link', { name: /^From Hevy, / });

async function begin(page: Page, user: string) {
  await signIn(page, user);
  await startProgram(page);
}

/** Opens the list, and waits as somebody does who reads it first. */
async function open(page: Page) {
  await page.goto('/workouts');
  await expect(button(page, 'newWorkouts.act')).toBeEnabled();
}

async function look(page: Page) {
  // Right after another press it would be taken for the rest of that one.
  await page.waitForTimeout(500);
  await button(page, 'newWorkouts.act').tap();
}

async function count(page: Page, answer: (route: Route) => unknown) {
  const sent: unknown[] = [];
  await page.route(LOOK, async (route) => {
    sent.push(route.request().postDataJSON());
    await answer(route);
  });
  return sent;
}

test('nothing new is said plainly, and nothing older than the program is taken', async ({
  page,
}) => {
  await begin(page, 'has-nothing-new');
  await open(page);
  for (const key of ['newWorkouts.does', 'newWorkouts.limit', 'newWorkouts.means'] as const)
    await expect(page.getByText(t(key))).toBeVisible();
  const sent = await count(page, (route) => route.continue());
  await look(page);
  await expect(form(page).getByText(NOTHING)).toBeVisible();
  expect(sent).toEqual([{ workout_id: null }]);
  await trainUnseen(page, { lift: 'Squat', before_program: true });
  await look(page);
  await expect.poll(() => sent.length).toBe(2);
  await expect(button(page, 'newWorkouts.act')).toBeEnabled();
  await expect(form(page).getByText(NOTHING)).toBeVisible();
  await expect(page.getByText(t('newWorkouts.foundHeading'))).toHaveCount(0);
  await expect(page.getByText(t('workouts.none'))).toBeVisible();
});

test('one workout that Hevy never announced is found, and its proposal waits', async ({ page }) => {
  await begin(page, 'was-never-announced');
  await trainUnseen(page, { lift: 'Squat' });
  const inHevy = await readHevy(page);
  await open(page);
  await expect(rows(page)).toHaveCount(0);
  await look(page);
  await expect(form(page).getByText(t('newWorkouts.found', { count: '1' }))).toBeVisible();
  await expect(found(page)).toHaveText([/^From Hevy, Squat, .*: A proposal for it waits/]);
  await expect(page.getByText(/^Ninety asked Hevy on .+ This is what became/)).toBeVisible();
  await expect(rows(page)).toHaveCount(1);
  expect(await readHevy(page)).toEqual(inHevy);
  // It is not found twice, and what was said of it goes as soon as Ninety looks again.
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await count(page, async (route) => {
    await held;
    await route.continue();
  });
  await look(page);
  await expect(form(page).getByText(t('newWorkouts.pending'))).toBeVisible();
  await expect(found(page)).toHaveCount(0);
  release();
  await expect(form(page).getByText(NOTHING)).toBeVisible();
  await expect(found(page)).toHaveCount(0);
  await expect(rows(page)).toHaveCount(1);
});

test('several workouts are each said, also one that is not from Ninety, and none twice', async ({
  page,
}) => {
  await begin(page, 'finds-several');
  // The list has a workout already, which the answer is not about.
  await train(page, { lift: 'Bench', logged: 'one_set' });
  await trainUnseen(page, { lift: 'Squat' });
  await trainUnseen(page, { lift: 'Deadlift', freely: true });
  await trainUnseen(page, { lift: 'Squat' });
  await open(page);
  await look(page);
  await expect(form(page).getByText(t('newWorkouts.found', { count: '3' }))).toBeVisible();
  await expect(found(page)).toHaveText([
    /Squat, .*A proposal for it waits/,
    /not from a Ninety routine/,
    /another proposal for this lift waits/,
  ]);
  await expect(rows(page)).toHaveCount(4);
  await expect(page.getByText(t('newWorkouts.full'))).toHaveCount(0);
});

test('more workouts than Ninety looks at: it says so, and that looking again does not help', async ({
  page,
}) => {
  await begin(page, 'trained-a-lot');
  for (let made = 0; made < 12; made += 1) await trainUnseen(page, { lift: 'Squat', freely: true });
  await open(page);
  await look(page);
  await expect(form(page).getByText(t('newWorkouts.found', { count: '10' }))).toBeVisible();
  await expect(found(page)).toHaveCount(10);
  await expect(page.getByText(t('newWorkouts.full'))).toBeVisible();
  await look(page);
  await expect(form(page).getByText(NOTHING)).toBeVisible();
  await expect(rows(page)).toHaveCount(10);
});

test('with automatic mode on it takes two steps, and several changes are written at once', async ({
  page,
}) => {
  await begin(page, 'looks-by-itself');
  await setDirectly(page, { automatic: true });
  await trainUnseen(page, { lift: 'Squat' });
  await trainUnseen(page, { lift: 'Deadlift' });
  const inHevy = await readHevy(page);
  await open(page);
  await expect(form(page).getByText(t('judging.on'))).toBeVisible();
  const sent = await count(page, (route) => route.continue());
  await look(page);
  expect(sent).toEqual([]);
  await button(page, 'newWorkouts.confirm').tap();
  await expect(form(page).getByText(t('newWorkouts.found', { count: '2' }))).toBeVisible();
  await expect(found(page)).toHaveText([/Squat, .*was made\.$/, /Deadlift, .*was made\.$/]);
  expect(sent).toEqual([{ workout_id: null }]);
  const now = await readHevy(page);
  const changed = Object.keys(now).filter((name) => `${now[name]}` !== `${inHevy[name]}`);
  expect(changed).toHaveLength(2);
  await page.goto('/changes');
  await page
    .getByRole('link', { name: /Deadlift/ })
    .first()
    .tap();
  await expect(page.getByText(/^Accepted by Ninety, in automatic mode, /)).toBeVisible();
});

test('automatic mode that was turned on elsewhere is found out before it looks', async ({
  page,
}) => {
  await begin(page, 'looks-in-another-mode');
  await trainUnseen(page, { lift: 'Squat' });
  await open(page);
  await expect(form(page).getByText(t('judging.off'))).toBeVisible();
  await setDirectly(page, { automatic: true });
  const sent = await count(page, (route) => route.continue());
  await look(page);
  await expect(alert(page)).toHaveText(t('judging.modeChanged'));
  await expect(form(page).getByText(t('judging.turnedOn'))).toBeVisible();
  await expect(button(page, 'newWorkouts.act')).toBeVisible();
  expect(sent).toEqual([]);
  await look(page);
  await expect(button(page, 'newWorkouts.confirm')).toBeEnabled();
  expect(sent).toEqual([]);
});

test('settings that cannot be read are treated like automatic mode', async ({ page }) => {
  await begin(page, 'looks-without-settings');
  await page.route('/api/v1/settings', (route) => route.abort());
  await open(page);
  await expect(form(page).getByText(t('judging.unknown'))).toBeVisible();
  const sent = await count(page, (route) => route.continue());
  await look(page);
  await expect(button(page, 'newWorkouts.confirm')).toBeVisible();
  expect(sent).toEqual([]);
});

test('a paused Ninety looks and says that the workout moved nothing', async ({ page }) => {
  await begin(page, 'looks-while-paused');
  await setDirectly(page, { paused: true });
  await trainUnseen(page, { lift: 'Squat' });
  await open(page);
  await expect(page.getByText(t('workouts.paused'))).toBeVisible();
  await look(page);
  await expect(found(page)).toHaveText([/It moved no lift: Ninety was paused\.$/]);
  // Once it goes on, the same workout is judged.
  await setDirectly(page, { paused: false });
  await look(page);
  await expect(found(page)).toHaveText([/A proposal for it waits/]);
});

test('without a program there is nothing to look for', async ({ page }) => {
  await signIn(page, 'looks-without-a-program');
  await page.goto('/workouts');
  await expect(page.getByText(t('workouts.none'))).toBeVisible();
  await expect(button(page, 'newWorkouts.act')).toHaveCount(0);
  // A program that comes later puts nothing where the rows are.
  await startProgram(page);
  await page.evaluate(() => void window.dispatchEvent(new Event('visibilitychange')));
  await page.waitForTimeout(500);
  await expect(button(page, 'newWorkouts.act')).toHaveCount(0);
});

test('Hevy that is silent, refuses or lets nobody in, and too many requests', async ({ page }) => {
  await begin(page, 'cannot-look-for-new');
  await trainUnseen(page, { lift: 'Squat' });
  await open(page);
  const says = new Set<string>();
  for (const reads of ['silent', 'refuses'] as const) {
    await moveHevy(page, { reads });
    await look(page);
    await expect(alert(page)).toContainText(/Hevy/);
    await expect(form(page).getByText(t('judging.failed'))).toBeVisible();
    says.add((await alert(page).textContent()) ?? '');
  }
  const detail = 'Too many requests. Try again in a minute.';
  await page.route(LOOK, (route) =>
    route.fulfill({ status: 429, json: { detail, codes: ['rate_limited'], fields: {} } }),
  );
  await look(page);
  await expect(alert(page)).toHaveText(detail);
  await page.unroute(LOOK);
  await moveHevy(page, { reads: 'signed_out' });
  await look(page);
  await expect(alert(page)).toHaveText('Hevy no longer lets Ninety in. Sign in again.');
  // A button would act at once, and the rows stood where it would come.
  await expect(button(page, 'signIn.continue')).toHaveCount(0);
  await page.getByRole('link', { name: t('home.reconnectLink') }).tap();
  await expect(page).toHaveURL('/access');
});

test('a look whose answer is lost is not said to have failed, and can be sent again', async ({
  page,
}) => {
  await begin(page, 'loses-a-look');
  await trainUnseen(page, { lift: 'Squat' });
  await open(page);
  const sent = await count(page, async (route) => {
    await route.fetch();
    await route.abort();
  });
  await look(page);
  await expect(alert(page)).toHaveText(t('newWorkouts.lost'));
  await expect(form(page).getByText(t('judging.unsure'))).toBeVisible();
  await expect(rows(page)).toHaveCount(1);
  expect(sent).toHaveLength(1);
  await page.unroute(LOOK);
  await look(page);
  await expect(form(page).getByText(NOTHING)).toBeVisible();
  await expect(alert(page)).toHaveCount(0);
  await expect(rows(page)).toHaveCount(1);
});

test('leaving while it looks drops nothing, and it looks once', async ({ page }) => {
  await begin(page, 'leaves-while-looking');
  await trainUnseen(page, { lift: 'Squat' });
  await open(page);
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const sent = await count(page, async (route) => {
    await held;
    await route.continue();
  });
  await look(page);
  await expect(form(page).getByText(t('newWorkouts.pending'))).toBeVisible();
  await page.getByRole('link', { name: t('workouts.homeLink') }).tap();
  await page.getByRole('link', { name: t('home.workoutsLink') }).tap();
  await expect(button(page, 'newWorkouts.act')).toBeDisabled();
  release();
  await expect(found(page)).toHaveCount(1);
  expect(sent).toHaveLength(1);
});

for (const width of [390, 1280]) {
  test(`${width} px: no answer moves an action`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await begin(page, `measures-an-answer-${width}`);
    await open(page);
    const place = async () => [
      await button(page, 'newWorkouts.act').boundingBox(),
      await button(page, 'simulate.act').boundingBox(),
    ];
    const heading = page.getByRole('heading', { level: 1 });
    await heading.scrollIntoViewIfNeeded();
    await look(page);
    await expect(form(page).getByText(NOTHING)).toBeVisible();
    // Of a single line, whichever sentence it is.
    const line = form(page).getByRole('status');
    expect((await line.boundingBox())?.height).toBeLessThanOrEqual(24);
    const stood = await place();
    await trainUnseen(page, { lift: 'Squat' });
    await look(page);
    await expect(found(page)).toHaveCount(1);
    expect(await place()).toEqual(stood);
    await moveHevy(page, { reads: 'silent' });
    await look(page);
    await expect(alert(page)).toBeVisible();
    expect(await place()).toEqual(stood);
    expect((await line.boundingBox())?.height).toBeLessThanOrEqual(24);
    await page.reload();
    await expect(button(page, 'newWorkouts.act')).toBeEnabled();
    expect(await place()).toEqual(stood);
  });
}
