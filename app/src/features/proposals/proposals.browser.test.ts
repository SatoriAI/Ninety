import { expect, type Page } from '@playwright/test';

import { t } from '@/i18n/t';

import { afterAWorkout } from '../../../browser-tests/afterAWorkout';
import { askAsAccount, proposeSamples, readDefaults } from '../../../browser-tests/asAccount';
import { expectEffect } from '../../../browser-tests/expectEffect';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const card = (page: Page, name: string) => page.getByRole('article', { name, exact: true });
const rows = (page: Page) => page.getByRole('link', { name: /^New program: / });

async function open(page: Page, id: string) {
  await page.goto(`/proposals/${id}`);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
}

test('a new program is on the screen exactly as the API gives it', async ({ page }) => {
  await signIn(page, 'reads-a-proposal');
  const { id, effect } = await proposeSamples(page);
  await open(page, id);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('New program');
  await expect(page.getByText(/^Prepared by you, .*20\d\d/)).toBeVisible();
  await expect(page.getByText(t('proposalState.pending'))).toBeVisible();
  await expect(button(page, t('accept.accept'))).toBeEnabled();
  await expect(page.getByText(t('accept.first'))).toBeVisible();
  // Hevy holds none of these routines yet.
  await expect(page.getByText(t('proposal.replaces'))).toHaveCount(0);
  await expectEffect(page, effect);
});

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
  const verdicts = [
    { track: 'squat', name: 'Squat', outcome: 'skipped', held: null, explanation: null },
  ];
  await page.route(`/api/v1/proposals/${real.id}`, (route) =>
    route.fulfill({ json: { ...real, kind: 'skip', effect: { ...real.effect, verdicts } } }),
  );
  await open(page, real.id);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Skip a week');
  await expect(page.getByText('Squat: this week is skipped, without a workout')).toBeVisible();
  await expect(page.getByRole('heading', { name: t('effect.verdicts') })).toHaveCount(0);
});

test('a routine that was written once and is gone from Hevy is called a new one', async ({
  page,
}) => {
  await signIn(page, 'lost-a-routine');
  const proposal = afterAWorkout(await proposeSamples(page));
  const [gone] = proposal.effect.routines;
  if (!gone?.before) throw new Error('The proposal has no routine that was written before.');
  const routines = [{ ...gone, replaces: false }];
  await page.route(`/api/v1/proposals/${proposal.id}`, (route) =>
    route.fulfill({ json: { ...proposal, effect: { ...proposal.effect, routines } } }),
  );
  await open(page, proposal.id);
  await expect(card(page, `${gone.name}, routine before`)).toBeVisible();
  await expect(card(page, `${gone.name}, new routine`)).toBeVisible();
  await expect(card(page, `${gone.name}, routine after`)).toHaveCount(0);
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

test('a proposal says when the program is a demo, on its screen and in the list', async ({
  page,
}) => {
  await signIn(page, 'proposes-a-demo');
  const demo = await proposeSamples(page);
  expect(demo.demo).toBe(true);
  await open(page, demo.id);
  await expect(page.getByText(t('proposal.demo'))).toBeVisible();
  await page.getByRole('link', { name: t('proposal.listLink') }).tap();
  await expect(rows(page)).toHaveText([/, demo program$/]);
  await page.route(`/api/v1/proposals/${demo.id}`, (route) =>
    route.fulfill({ json: { ...demo, demo: false } }),
  );
  await page.route('/api/v1/proposals?**', (route) =>
    route.fulfill({ json: { items: [{ ...demo, demo: false }], next_cursor: null } }),
  );
  await page.reload();
  await expect(rows(page)).not.toHaveText([/demo/]);
  await rows(page).tap();
  await expect(button(page, t('accept.accept'))).toBeVisible();
  await expect(page.getByText(t('proposal.demo'))).toHaveCount(0);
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
  await expect(page.getByText(t('proposalState.rejected'))).toBeVisible();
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
  await expect(page.getByText(t('effect.noRoutines')).first()).toBeVisible();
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
  await expect(page.getByText(t('proposalState.rejected'))).toBeVisible();
  await expect(page.getByText(/^Decided on /)).toBeVisible();
  // The button that had the focus is gone, and what it did is where the focus is now.
  await expect(page.locator(':focus')).toHaveText(t('proposalState.rejected'));
  await expect(page.locator(':focus')).not.toHaveAttribute('role', 'status');
  await expect(button(page, t('proposal.rejectConfirm'))).toHaveCount(0);
  await expect(button(page, t('accept.accept'))).toHaveCount(0);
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
  await expect(page.getByText(t('proposalState.rejected'))).toBeVisible();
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
  await expect(page.getByText(t('proposalState.applied'))).toBeVisible();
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
    await expect(page.getByText(t(`proposalState.${status}`))).toBeVisible();
    await expect(button(page, t('proposal.reject'))).toHaveCount(0);
    await expect(page.getByText(t('proposal.replaces'))).toHaveCount(0);
    await expect(button(page, t('accept.accept'))).toHaveCount(0);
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
  await button(page, t('record.tryAgain')).tap();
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

for (const [how, first, confirm] of [
  ['accepted', 'accept.accept', 'accept.confirm'],
  ['rejected', 'proposal.reject', 'proposal.rejectConfirm'],
] as const) {
  test(`a proposal that is gone when it is ${how} says so, and leads on`, async ({ page }) => {
    await signIn(page, `is-gone-when-${how}`);
    const { id } = await proposeSamples(page);
    await page.goto(`/proposals/${id}`);
    await expect(button(page, t(first))).toBeEnabled();
    // Ninety deletes old proposals of an assistant. The API answers as for any that is not there.
    await page.route(new RegExp(`/api/v1/proposals/${id}(/|$)`), (route) =>
      route.continue({
        url: route.request().url().replace(`/proposals/${id}`, '/proposals/99999999'),
      }),
    );
    await button(page, t(first)).tap();
    await button(page, t(confirm)).tap();
    await expect(page.locator(':focus')).toHaveText(t('proposal.gone'));
    await expect(page.getByText(t('proposal.goneHint'))).toBeVisible();
    await expect(page.getByText('Not Found')).toHaveCount(0);
    await expect(page.getByText(t('proposalState.pending'))).toHaveCount(0);
    await expect(button(page, t(first))).toHaveCount(0);
    await page.getByRole('link', { name: t('proposal.listLink') }).tap();
    await expect(page).toHaveURL('/proposals');
  });
}
