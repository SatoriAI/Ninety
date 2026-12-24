import { expect, type Page } from '@playwright/test';

import type { components } from '@/api/schema';
import { t } from '@/i18n/t';

import { askAsAccount, proposeSamples, readDefaults } from '../../../browser-tests/asAccount';
import { expectRoutine, expectTrainingMax } from '../../../browser-tests/expectRoutine';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

type Schemas = components['schemas'];
type Proposal = Schemas['Proposal'];

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const card = (page: Page, name: string) => page.getByRole('article', { name, exact: true });
const rows = (page: Page) => page.getByRole('link', { name: /^New program: / });

async function open(page: Page, id: string) {
  await page.goto(`/proposals/${id}`);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
}

async function expectPosition(page: Page, name: string, position: Schemas['TrackPosition']) {
  const shown = card(page, name);
  await expect(shown).toContainText(`Cycle ${position.cycle}, week ${position.week}`);
  await expectTrainingMax(shown, position.training_max);
  for (const { amrap, missed } of position.results) {
    for (const quoted of [amrap, missed]) {
      if (!quoted) continue;
      const { weight, reps, prescribed_reps } = quoted;
      await expect(shown).toContainText(
        `${weight.amount} ${weight.unit}, ${reps} reps, ${prescribed_reps} planned`,
      );
    }
  }
}

/** Every weight, line and note of the effect is on the screen as the API wrote it. */
async function expectEffect(page: Page, { tracks, routines }: Schemas['Effect']) {
  const both = [...tracks, ...routines];
  const cards = both.map(({ before }) => (before ? 2 : 1)).reduce((sum, one) => sum + one, 0);
  await expect(page.getByRole('article')).toHaveCount(cards);
  for (const { before, after } of tracks) {
    const { name } = after;
    if (before) await expectPosition(page, `${name}, now`, before);
    await expectPosition(page, `${name}, ${before ? 'after' : 'new'}`, after);
  }
  for (const { name, before, after } of routines) {
    const [now, next] = [
      `${name}, routine now`,
      `${name}, ${before ? 'routine after' : 'new routine'}`,
    ];
    if (before) await expectRoutine(card(page, now), before, now);
    await expectRoutine(card(page, next), after, next);
  }
}

test('a new program is on the screen exactly as the API gives it', async ({ page }) => {
  await signIn(page, 'reads-a-proposal');
  const { id, effect } = await proposeSamples(page);
  await open(page, id);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('New program');
  await expect(page.getByText(/^Prepared by you, .*20\d\d/)).toBeVisible();
  await expect(page.getByRole('status')).toHaveText(t('proposalState.pending'));
  await expect(page.getByText(t('proposal.acceptingComesNext'))).toBeVisible();
  // Hevy holds none of these routines yet.
  await expect(page.getByText(t('proposal.replaces'))).toHaveCount(0);
  await expectEffect(page, effect);
});

/** A workout's proposal, which nothing can make yet: a real answer, with weights no number holds. */
function afterAWorkout(real: Proposal): Proposal {
  let made = 0;
  const strange = (unit: 'kg' | 'lb' = 'kg') =>
    ({ amount: `${(made += 1)}2345678901234567890.${made}0`, unit }) as const;
  const explained = () => ({
    weight: strange(),
    explanation: `as the API says: ${(made += 1)}.50`,
  });
  const quoted = (position: number) => ({
    position,
    weight: strange(),
    reps: 3,
    prescribed_reps: 5,
  });
  const position = (from: Schemas['TrackPosition'], week: number) => ({
    ...from,
    week,
    training_max: explained(),
    results: [
      { week: 1, outcome: 'complete_missed', amrap: quoted(3), missed: quoted(2) } as const,
    ],
  });
  const routine = (from: Schemas['RoutinePlan']) => ({
    ...from,
    exercises: from.exercises.map((exercise) => ({
      ...exercise,
      training_max: explained(),
      sets: exercise.sets.map((set) => ({ ...set, load: explained() })),
      note: [`  ${strange().amount}  kg`, '', 'last line '],
    })),
  });
  const [track] = real.effect.tracks;
  const [planned, created] = real.effect.routines;
  if (!track || !planned || !created) throw new Error('The API proposed no routines.');
  return {
    ...real,
    kind: 'workout',
    origin: 'workout',
    workout_id: '1',
    effect: {
      verdicts: [
        { track: 'overhead_press', outcome: 'complete_missed', held: null, explanation: null },
        { track: 'squat', outcome: null, held: 'partial', explanation: '2 of 3  main sets logged' },
      ],
      tracks: [
        { track: track.track, before: position(track.after, 1), after: position(track.after, 2) },
      ],
      preferences: null,
      routines: [
        { ...planned, before: routine(planned.after), after: routine(planned.after) },
        { ...created, before: null, after: routine(created.after) },
      ],
    },
  };
}

test("a workout's proposal shows its verdicts, both sides, and weights no arithmetic survives", async ({
  page,
}) => {
  await signIn(page, 'reads-after-a-workout');
  const proposal = afterAWorkout(await proposeSamples(page));
  await page.route(`/api/v1/proposals/${proposal.id}`, (route) =>
    route.fulfill({ json: proposal }),
  );
  await open(page, proposal.id);
  await expect(page.getByText(/^Prepared from a workout, /)).toBeVisible();
  await expect(page.getByRole('heading', { name: t('effect.verdicts') })).toBeVisible();
  await expect(page.getByText('Overhead press: week completed with missed reps')).toBeVisible();
  const held = page.getByText(/^Squat stays where it is/);
  await expect(held).toHaveJSProperty(
    'textContent',
    'Squat stays where it is: 2 of 3  main sets logged',
  );
  await expectEffect(page, proposal.effect);
  const warning = await page.getByText(t('proposal.replaces')).boundingBox();
  const reject = await button(page, t('proposal.reject')).boundingBox();
  expect(warning?.y).toBeLessThan(reject?.y ?? 0);
});

test('a skip is shown as a skip, and says nothing of a workout', async ({ page }) => {
  await signIn(page, 'reads-a-skip');
  const real = await proposeSamples(page);
  const verdicts = [{ track: 'squat', outcome: 'skipped', held: null, explanation: null }];
  await page.route(`/api/v1/proposals/${real.id}`, (route) =>
    route.fulfill({ json: { ...real, kind: 'skip', effect: { ...real.effect, verdicts } } }),
  );
  await open(page, real.id);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Skip a week');
  await expect(page.getByText('Squat: this week is skipped, without a workout')).toBeVisible();
  await expect(page.getByRole('heading', { name: t('effect.verdicts') })).toHaveCount(0);
});

test('two proposals of one kind are told apart by their lifts', async ({ page }) => {
  await signIn(page, 'has-two-of-a-kind');
  const real = await proposeSamples(page);
  const items = real.effect.tracks.slice(0, 2).map((track, id) => ({
    ...real,
    id: String(id),
    kind: 'training_max',
    effect: { ...real.effect, tracks: [track] },
  }));
  await page.route('/api/v1/proposals*', (route) =>
    route.fulfill({ json: { items, next_cursor: null } }),
  );
  await page.goto('/proposals');
  await expect(page.getByRole('link', { name: /^New training max, / })).toHaveText([
    /^New training max, Overhead press: Waiting, /,
    /^New training max, Deadlift: Waiting, /,
  ]);
});

test('while a rejection is on its way, nothing asks again', async ({ page }) => {
  await signIn(page, 'rejects-slowly');
  const { id } = await proposeSamples(page);
  await open(page, id);
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route('**/reject', async (route) => {
    await held;
    await route.continue();
  });
  await button(page, t('proposal.reject')).tap();
  await button(page, t('proposal.rejectConfirm')).tap();
  await expect(button(page, t('proposal.rejectConfirm'))).toBeDisabled();
  await expect(button(page, t('proposal.keep'))).toBeDisabled();
  release();
  await expect(page.getByRole('status')).toHaveText(t('proposalState.rejected'));
});

test('a change of settings shows both sides, and says when no routine changes', async ({
  page,
}) => {
  await signIn(page, 'reads-settings');
  const real = await proposeSamples(page);
  const [before, after] = await readDefaults(page);
  const effect = { verdicts: [], tracks: [], preferences: { before, after }, routines: [] };
  await page.route(`/api/v1/proposals/${real.id}`, (route) =>
    route.fulfill({ json: { ...real, kind: 'preferences', effect } }),
  );
  await open(page, real.id);
  await expect(card(page, t('effect.settingsBefore'))).toContainText('Bar: 20 kg');
  await expect(card(page, t('effect.settingsAfter'))).toContainText('Bar: 45 lb');
  await expect(page.getByText(t('effect.noRoutines'))).toBeVisible();
});

test('rejecting takes two steps, is shown, and frees the lifts', async ({ page }) => {
  await signIn(page, 'rejects');
  const { id } = await proposeSamples(page);
  await open(page, id);
  await button(page, t('proposal.reject')).tap();
  await button(page, t('proposal.keep')).tap();
  await expect(button(page, t('proposal.reject'))).toBeVisible();
  const read = async () => (await askAsAccount(page, 'GET', `/proposals/${id}`)).json();
  expect(await read()).toMatchObject({ status: 'pending' });
  await button(page, t('proposal.reject')).tap();
  await button(page, t('proposal.rejectConfirm')).tap();
  await expect(page.getByRole('status')).toHaveText(t('proposalState.rejected'));
  await expect(page.getByText(/^Decided on /)).toBeVisible();
  await expect(button(page, t('proposal.rejectConfirm'))).toHaveCount(0);
  await expect(page.getByText(t('proposal.acceptingComesNext'))).toHaveCount(0);
  expect(await read()).toMatchObject({ status: 'rejected' });
  await page.getByRole('link', { name: t('proposal.homeLink') }).tap();
  await expect(page.getByText(t('home.noPending'))).toBeVisible();
  await proposeSamples(page);
});

test('a rejection that fails says why, and can be tried again', async ({ page }) => {
  await signIn(page, 'fails-to-reject');
  const { id } = await proposeSamples(page);
  await open(page, id);
  await page.route('**/reject', (route) => route.abort());
  await button(page, t('proposal.reject')).tap();
  await button(page, t('proposal.rejectConfirm')).tap();
  await expect(page.getByRole('alert')).toHaveText(t('error.unreachable'));
  await page.unroute('**/reject');
  await button(page, t('proposal.rejectConfirm')).tap();
  await expect(page.getByRole('status')).toHaveText(t('proposalState.rejected'));
});

test('a proposal that was accepted elsewhere is read again when rejecting is refused', async ({
  page,
}) => {
  await signIn(page, 'rejects-too-late');
  const proposal = await proposeSamples(page);
  await open(page, proposal.id);
  await page.route(`/api/v1/proposals/${proposal.id}`, (route) =>
    route.fulfill({ json: { ...proposal, status: 'applied' } }),
  );
  await page.route('**/reject', (route) =>
    route.fulfill({
      status: 409,
      json: { detail: 'Already applied.', codes: ['proposal_applied'], fields: {} },
    }),
  );
  await button(page, t('proposal.reject')).tap();
  await button(page, t('proposal.rejectConfirm')).tap();
  await expect(page.getByRole('status')).toHaveText(t('proposalState.applied'));
  await expect(button(page, t('proposal.rejectConfirm'))).toHaveCount(0);
});

for (const status of ['stale', 'applied', 'rejected'] as const) {
  test(`a proposal that is ${status} says so and offers no action`, async ({ page }) => {
    await signIn(page, `reads-${status}`);
    const proposal = afterAWorkout(await proposeSamples(page));
    await page.route(`/api/v1/proposals/${proposal.id}`, (route) =>
      route.fulfill({ json: { ...proposal, status } }),
    );
    await open(page, proposal.id);
    await expect(page.getByRole('status')).toHaveText(t(`proposalState.${status}`));
    await expect(button(page, t('proposal.reject'))).toHaveCount(0);
    await expect(page.getByText(t('proposal.replaces'))).toHaveCount(0);
    await expect(page.getByText(t('proposal.acceptingComesNext'))).toHaveCount(0);
  });
}

test("another account's proposal and an unknown one are not found", async ({ page, browser }) => {
  await signIn(page, 'owns-a-proposal');
  const { id } = await proposeSamples(page);
  const context = await browser.newContext({ baseURL: new URL(page.url()).origin, hasTouch: true });
  const other = await context.newPage();
  await signIn(other, 'owns-nothing');
  for (const asked of [id, '999999999', 'made-up']) {
    await other.goto(`/proposals/${asked}`);
    await expect(other.getByRole('heading', { level: 1 })).toHaveText(t('proposal.notFound'));
  }
  await other.getByRole('link', { name: t('proposal.listLink') }).tap();
  await expect(other.getByText(t('proposals.none'))).toBeVisible();
  await context.close();
});

test('a proposal that cannot be read is an error that can be tried again', async ({ page }) => {
  await signIn(page, 'cannot-read');
  const { id } = await proposeSamples(page);
  const refusal = { detail: 'Not now.', codes: ['rate_limited'], fields: {} };
  await page.route(`/api/v1/proposals/${id}`, (route) =>
    route.fulfill({ status: 429, json: refusal }),
  );
  await page.goto(`/proposals/${id}`);
  await expect(page.getByRole('alert')).toHaveText(refusal.detail);
  await page.unroute(`/api/v1/proposals/${id}`);
  await button(page, t('proposal.tryAgain')).tap();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('New program');
});

test('the list is newest first, goes on page by page, and is filtered by status', async ({
  page,
}) => {
  test.setTimeout(60_000);
  await signIn(page, 'has-many');
  const [preferences] = await readDefaults(page);
  const ids: string[] = [];
  for (let made = 0; made < 22; made += 1) {
    const { id } = await proposeSamples(page, preferences);
    ids.unshift(id);
    if (made < 21)
      expect((await askAsAccount(page, 'POST', `/proposals/${id}/reject`)).ok()).toBe(true);
  }
  const shown = () => rows(page).evaluateAll((all) => all.map((e) => e.getAttribute('href')));
  const links = ids.map((id) => `/proposals/${id}`);
  await page.getByRole('link', { name: t('home.proposalsLink') }).tap();
  await expect(rows(page)).toHaveCount(20);
  expect(await shown()).toEqual(links.slice(0, 20));

  await page.route('/api/v1/proposals?*cursor=*', (route) => route.fulfill({ status: 400 }));
  await button(page, t('proposals.more')).tap();
  await expect(page.getByRole('alert')).toHaveText(t('error.unexpected'));
  await expect(rows(page)).toHaveCount(20);
  await page.unroute('/api/v1/proposals?*cursor=*');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route('/api/v1/proposals?*cursor=*', async (route) => {
    await held;
    await route.continue();
  });
  await button(page, t('proposals.more')).tap();
  await expect(button(page, t('proposals.more'))).toBeDisabled();
  release();
  await expect(rows(page)).toHaveCount(22);
  expect(await shown()).toEqual(links);
  await expect(button(page, t('proposals.more'))).toHaveCount(0);

  await button(page, 'Waiting').tap();
  await expect(page).toHaveURL('/proposals?status=pending');
  await expect(rows(page)).toHaveCount(1);
  await page.reload();
  await expect(rows(page)).toHaveCount(1);
  await expect(button(page, 'Waiting')).toHaveAttribute('aria-pressed', 'true');
  await button(page, 'Out of date').tap();
  await expect(page.getByText(t('proposals.noneOfStatus'))).toBeVisible();
  await button(page, t('proposals.all')).tap();
  await expect(rows(page)).toHaveCount(20);
  await expect(page).toHaveURL('/proposals');
});

for (const width of [390, 1280, 1920]) {
  test(`the new screens fit ${width} pixels, with controls that can be hit`, async ({ page }) => {
    await signIn(page, `measures-${width}`);
    await page.setViewportSize({ width, height: 844 });
    const proposal = afterAWorkout(await proposeSamples(page));
    await page.route(`/api/v1/proposals/${proposal.id}`, (route) =>
      route.fulfill({ json: proposal }),
    );
    for (const path of ['/', '/set-up', '/proposals', `/proposals/${proposal.id}`]) {
      await page.goto(path);
      await expect(page.getByRole('button').first()).toBeVisible();
      const all = page.locator('button, input, a, [role="button"], [role="article"]');
      const boxes = await all.evaluateAll((every) => every.map((e) => e.getBoundingClientRect()));
      for (const { left, right, height } of boxes) {
        expect(left).toBeGreaterThanOrEqual(0);
        expect(right).toBeLessThanOrEqual(width);
        expect(height).toBeGreaterThanOrEqual(48);
      }
    }
    const sides = await page
      .getByRole('article')
      .evaluateAll((all) => all.slice(0, 2).map((e) => e.getBoundingClientRect().top));
    expect(sides[0] === sides[1]).toBe(width > 390);
    // Lines do not grow with the screen.
    const main = await page.getByRole('main').boundingBox();
    expect(main?.width).toBe(Math.min(width, 1008));
  });
}
