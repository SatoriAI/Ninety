import { expect, type Page, type Route } from '@playwright/test';

import type { components } from '@/api/schema';
import { t, type MessageKey } from '@/i18n/t';

import { afterAWorkout } from '../../../browser-tests/afterAWorkout';
import {
  acceptDirectly,
  acceptSkip,
  askAsAccount,
  moveHevy,
  proposeSamples,
  proposeSkip,
  readChange,
  readHevy,
  startProgram,
  undoDirectly,
} from '../../../browser-tests/asAccount';
import { expectEffect } from '../../../browser-tests/expectEffect';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

type Schemas = components['schemas'];

const UNDO = '**/api/v1/changes/*/undo';

const button = (page: Page, key: MessageKey) =>
  page.getByRole('button', { name: t(key), exact: true });
const written = (page: Page, lift: string) =>
  page.getByRole('article', { name: lift, exact: true });

async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
}

async function undo(page: Page) {
  await button(page, 'undo.undo').tap();
  await button(page, 'undo.confirm').tap();
}

/** Signs in with a program and one skipped week, and opens the change that skipped it. */
async function openSkip(page: Page, user: string): Promise<string> {
  await signIn(page, user);
  await startProgram(page);
  const id = await acceptSkip(page, 'squat');
  await open(page, `/changes/${id}`);
  return id;
}

/** Counts what is sent to undo, and holds the answers back until `release`. */
async function holdUndo(page: Page) {
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const sent: string[] = [];
  await page.route(UNDO, async (route) => {
    sent.push(new URL(route.request().url()).pathname);
    const answer = await route.fetch();
    await held;
    await route.fulfill({ response: answer });
  });
  return { sent, release };
}

/** Changes that can be undone, each with what it moved on the home page. */
const CHANGES = [
  {
    what: 'a skip',
    make: async (page: Page) => (await proposeSkip(page, 'squat')).id,
    workout: false,
  },
  {
    what: 'a new training max',
    make: async (page: Page) => {
      const data = { method: 'direct', weight: { amount: '140', unit: 'kg' } };
      const path = '/program/tracks/squat/training-max';
      return (await (await askAsAccount(page, 'POST', path, data)).json()).id;
    },
    workout: false,
  },
  {
    what: "a workout's change",
    make: async (page: Page) => {
      const data = { track: 'squat', result: 'as_planned' };
      return (await (await askAsAccount(page, 'POST', '/demo/workouts', data)).json()).proposal_id;
    },
    workout: true,
  },
] as const;

for (const { what, make, workout } of CHANGES) {
  test(`undoing ${what} puts back the program and what Hevy held`, async ({ page }) => {
    await signIn(page, `undoes-${what}`.replaceAll(/[ ']/g, '-'));
    await startProgram(page);
    const read = async () => (await askAsAccount(page, 'GET', '/program')).json();
    const before: Schemas['Program'] = await read();
    const held = await readHevy(page);
    const { change_id } = await acceptDirectly(page, await make(page));
    expect(await readHevy(page)).not.toEqual(held);

    await open(page, `/changes/${change_id}`);
    await expect(page.getByText(t('undo.program'))).toBeVisible();
    await expect(page.getByText(t('undo.notRestored'))).toBeVisible();
    await expect(page.getByText(t('undo.workout'))).toHaveCount(workout ? 1 : 0);
    await undo(page);
    // The person is taken to the undo, which is a change of its own.
    await expect(page.getByText(/^Undone by you, /)).toBeVisible();
    await expect(page.locator(':focus')).toHaveText('Undo');
    await expect(page.getByText(/^Accepted by/)).toHaveCount(0);
    await expect(written(page, 'Squat')).toContainText(t('write.putBack'));
    await expect(page.getByText(t('change.finished'))).toBeVisible();
    await expect(button(page, 'undo.undo')).toHaveCount(0);
    const undone = await readChange(page, page.url().split('/').at(-1) ?? '');
    await expectEffect(page, undone.effect);

    expect(await readHevy(page)).toEqual(held);
    const after: Schemas['Program'] = await read();
    expect(
      after.tracks.map(({ cycle, week, training_max }) => [cycle, week, training_max]),
    ).toEqual(before.tracks.map(({ cycle, week, training_max }) => [cycle, week, training_max]));

    await page.getByRole('link', { name: /^Undoes: / }).tap();
    await expect(page).toHaveURL(`/changes/${change_id}`);
    await expect(page.getByText(t('change.undone'))).toBeVisible();
    await expect(page.getByRole('link', { name: /^The undo: Undo, Squat, / })).toBeVisible();
    await expect(button(page, 'undo.undo')).toHaveCount(0);
    await page.getByRole('link', { name: t('change.homeLink') }).tap();
    const squat = page.getByRole('article', { name: 'Squat', exact: true });
    await expect(squat).toContainText('Cycle 1, week 1');
    await expect(squat).toContainText('Training max: 110 kg');
    await expect(page.getByText('Squat: in Hevy')).toBeVisible();

    await page.getByRole('link', { name: t('home.changesLink') }).tap();
    const rows = page.getByRole('link', { name: /20\d\d/ });
    await expect(rows).toHaveText([/^Undo, Squat, [^,]*$/, /, undone$/, /^New program, [^,]*$/]);

    if (workout) {
      const { items } = await (await askAsAccount(page, 'GET', '/workouts')).json();
      expect(items).toMatchObject([{ status: 'undone' }]);
      await open(
        page,
        `/proposals/${undone.undoes && (await readChange(page, undone.undoes)).proposal_id}`,
      );
      // The proposal says what the workout did, and that it does not stand any more.
      await expect(page.getByText(t('change.undone'))).toBeVisible();
    }
  });
}

test('what was changed in Hevy since then is replaced by what the record holds', async ({
  page,
}) => {
  await signIn(page, 'edits-before-undoing');
  await startProgram(page);
  const held = await readHevy(page);
  const id = await acceptSkip(page, 'overhead_press');
  await moveHevy(page, { renames: true });
  expect(Object.keys(await readHevy(page))).toContain('Renamed by hand');
  await open(page, `/changes/${id}`);
  await undo(page);
  await expect(written(page, 'Overhead press')).toContainText(t('write.differed'));
  expect(await readHevy(page)).toEqual(held);
});

test('only the change that can be undone offers it, and undoing walks back', async ({ page }) => {
  await signIn(page, 'walks-back');
  const first = await startProgram(page);
  const older = await acceptSkip(page, 'squat');
  const newer = await acceptSkip(page, 'deadlift');
  await open(page, `/changes/${older}`);
  await expect(page.getByText(t('change.finished'))).toBeVisible();
  await expect(button(page, 'undo.undo')).toHaveCount(0);
  await undoDirectly(page, newer);
  await page.reload();
  await expect(button(page, 'undo.undo')).toBeEnabled();
  await open(page, `/changes/${first}`);
  await expect(page.getByText(t('change.finished'))).toBeVisible();
  await expect(button(page, 'undo.undo')).toHaveCount(0);
});

test('a change without routines is undone without a word of writing', async ({ page }) => {
  await signIn(page, 'undoes-a-setting');
  await startProgram(page);
  const { preferences } = await (await askAsAccount(page, 'GET', '/program')).json();
  const data = { ...preferences, tm_ratio: 85 };
  const { id } = await (await askAsAccount(page, 'POST', '/program/preferences', data)).json();
  await open(page, `/changes/${(await acceptDirectly(page, id)).change_id}`);
  await expect(page.getByText(t('undo.routines'))).toHaveCount(0);
  await button(page, 'undo.undo').tap();
  await expect(button(page, 'undo.confirm')).toHaveCount(0);
  await button(page, 'undo.confirmNoWrite').tap();
  await expect(page.getByText(/^Undone by you, /)).toBeVisible();
  await expect(page.getByText(t('undo.plans'))).toHaveCount(0);
});

test('an undo by an assistant says who made it', async ({ page }) => {
  const id = await openSkip(page, 'has-an-assistant');
  const made = await undoDirectly(page, id);
  // No assistant can sign in here, so the actor is changed on its way.
  await page.route(`/api/v1/changes/${made.id}`, (route) =>
    route.fulfill({ json: { ...made, applied_by: 'assistant' } }),
  );
  await open(page, `/changes/${made.id}`);
  await expect(page.getByText(/^Undone by your AI assistant, /)).toBeVisible();
});

test('a half-finished undo is finished by sending the same undo again', async ({ page }) => {
  await signIn(page, 'finishes-an-undo');
  await startProgram(page);
  const held = await readHevy(page);
  const id = await acceptSkip(page, 'squat');
  await moveHevy(page, { writes: 'refuses' });
  await open(page, `/changes/${id}`);
  await undo(page);
  await expect(page.getByText(/^Undone by you, /)).toBeVisible();
  await expect(written(page, 'Squat')).toContainText(/^SquatNot written/);
  await expect(page.getByText(t('change.unfinished'))).toBeVisible();
  const made = page.url();
  await page.getByRole('link', { name: t('change.homeLink') }).tap();
  await page.getByRole('link', { name: 'Squat: not written into Hevy' }).tap();
  await expect(page).toHaveURL(made);

  await moveHevy(page, {});
  const { sent, release } = await holdUndo(page);
  await button(page, 'change.tryAgain').tap();
  await expect(page.getByText(t('accept.writing'))).toBeVisible();
  release();
  await expect(page.getByText(t('change.finished'))).toBeVisible();
  await expect(written(page, 'Squat')).toContainText(t('write.putBack'));
  // The undone change is named again, and not the undo.
  expect(sent).toEqual([`/api/v1/changes/${id}/undo`]);
  await expect(page).toHaveURL(made);
  expect(await readHevy(page)).toEqual(held);
});

test('an answer that is lost after the undo was made is read again, and nothing is sent twice', async ({
  page,
}) => {
  await openSkip(page, 'loses-the-undo');
  let sent = 0;
  await page.route(UNDO, async (route) => {
    sent += 1;
    await route.fetch();
    await route.abort();
  });
  await undo(page);
  await expect(page.getByText(t('change.undone'))).toBeVisible();
  await expect(page.locator(':focus')).toHaveText(t('change.undone'));
  await expect(button(page, 'undo.confirm')).toHaveCount(0);
  await page.getByRole('link', { name: /^The undo: / }).tap();
  await expect(page.getByText(/^Undone by you, /)).toBeVisible();
  expect(sent).toBe(1);
});

for (const [how, answer] of [
  ['no connection', (route: Route) => route.abort()],
  ['a proxy that gives up', (route: Route) => route.fulfill({ status: 502, body: '<html>' })],
] as const) {
  test(`undoing with ${how} says how it stands, and is sent again only when asked`, async ({
    page,
  }) => {
    await openSkip(page, `undo-is-cut-off-by-${how.replaceAll(' ', '-')}`);
    let sent = 0;
    await page.route(UNDO, async (route) => {
      sent += 1;
      await answer(route);
    });
    await undo(page);
    await expect(page.getByRole('alert')).toHaveText(t('undo.lost'));
    expect(sent).toBe(1);
    await page.unroute(UNDO);
    await button(page, 'undo.confirm').tap();
    await expect(page.getByText(/^Undone by you, /)).toBeVisible();
  });
}

test('when the change cannot be read either, the screen does not say how it stands', async ({
  page,
}) => {
  const id = await openSkip(page, 'undoes-offline');
  await page.route(UNDO, async (route) => {
    await page.route(`/api/v1/changes/${id}`, (read) => read.abort());
    await route.abort();
  });
  await undo(page);
  await expect(page.getByRole('alert').first()).toHaveText(t('write.lostUnread'));
});

test('leaving and coming back during the wait finds the undo, and sends nothing else', async ({
  page,
}) => {
  const id = await openSkip(page, 'leaves-while-undoing');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  let sent = 0;
  await page.route(UNDO, async (route) => {
    sent += 1;
    await held;
    await route.continue();
  });
  await undo(page);
  await expect(page.getByText(t('undo.writing'))).toBeVisible();
  await page.getByRole('link', { name: t('change.listLink') }).tap();
  await page.getByRole('link', { name: /^Skip a week, Squat/ }).tap();
  await expect(page).toHaveURL(`/changes/${id}`);
  await expect(page.getByText(t('undo.writing'))).toBeVisible();
  await expect(button(page, 'undo.undo')).toBeDisabled();
  release();
  await expect(page.getByText(t('change.undone'))).toBeVisible();
  await expect(page.locator(':focus')).toHaveText(t('change.undone'));
  await expect(page).toHaveURL(`/changes/${id}`);
  expect(sent).toBe(1);
});

test('the home page is read again when an undo ends there', async ({ page }) => {
  await openSkip(page, 'undoes-and-goes-home');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route(UNDO, async (route) => {
    await held;
    await route.continue();
  });
  await undo(page);
  await expect(page.getByText(t('undo.writing'))).toBeVisible();
  await page.getByRole('link', { name: t('change.homeLink') }).tap();
  const squat = page.getByRole('article', { name: 'Squat', exact: true });
  await expect(squat).toContainText('Cycle 1, week 2');
  release();
  await expect(squat).toContainText('Cycle 1, week 1');
  await expect(page).toHaveURL('/');
});

/** The change stands, and the sentence that says so is where the person is. */
async function expectNotTheLast(page: Page) {
  await expect(page.locator(':focus')).toHaveText(t('undo.notTheLast'));
  await expect(page.getByText(/^Accepted by you, /)).toBeVisible();
  for (const key of ['undo.undo', 'undo.confirm'] as const)
    await expect(button(page, key)).toHaveCount(0);
  for (const key of ['undo.program', 'change.undone'] as const)
    await expect(page.getByText(t(key))).toHaveCount(0);
}

test('a change that is not the last any more is read before it is sent', async ({ page }) => {
  await openSkip(page, 'undoes-too-late');
  const { sent } = await holdUndo(page);
  await button(page, 'undo.undo').tap();
  await acceptSkip(page, 'deadlift');
  await button(page, 'undo.confirm').tap();
  await expectNotTheLast(page);
  expect(sent).toEqual([]);
});

test('a refusal that the change is not the last is said, and the change is read again', async ({
  page,
}) => {
  const id = await openSkip(page, 'is-refused-an-undo');
  let newer = '';
  const answers: number[] = [];
  await page.route(UNDO, async (route) => {
    newer = await acceptSkip(page, 'deadlift');
    const answer = await route.fetch();
    answers.push(answer.status());
    await route.fulfill({ response: answer });
  });
  await undo(page);
  await expectNotTheLast(page);
  expect(answers).toEqual([409]);
  expect((await readChange(page, id)).undone_by).toBeNull();

  // It is about how things stood. When this is the last change again, it can be undone again.
  await page.unroute(UNDO);
  await undoDirectly(page, newer);
  await page.evaluate(() => void window.dispatchEvent(new Event('visibilitychange')));
  await expect(button(page, 'undo.undo')).toBeEnabled();
  await expect(page.getByText(t('undo.notTheLast'))).toHaveCount(0);
  await expect(page.getByRole('alert')).toHaveCount(0);
});

test('Hevy that cannot be reached, or lets nobody in, undoes nothing and says so', async ({
  page,
}) => {
  const id = await openSkip(page, 'hevy-refuses-an-undo');
  await moveHevy(page, { reads: 'silent' });
  await undo(page);
  await expect(page.getByRole('alert')).toContainText('Hevy cannot be reached.');
  await moveHevy(page, { reads: 'signed_out' });
  await button(page, 'undo.confirm').tap();
  await expect(page.getByRole('alert')).toHaveText('Hevy no longer lets Ninety in. Sign in again.');
  await expect(button(page, 'signIn.continue')).toBeEnabled();
  expect((await readChange(page, id)).undone_by).toBeNull();
  const detail = 'Too many requests. Try again in a minute.';
  await page.route(UNDO, (route) =>
    route.fulfill({ status: 429, json: { detail, codes: ['rate_limited'], fields: {} } }),
  );
  await button(page, 'undo.confirm').tap();
  await expect(page.getByRole('alert')).toHaveText(detail);
});

test('weights that no arithmetic survives are on an undo as the API wrote them', async ({
  page,
}) => {
  await signIn(page, 'reads-a-strange-undo');
  const proposal = await proposeSamples(page);
  await acceptDirectly(page, proposal.id);
  const made = await undoDirectly(page, await acceptSkip(page, 'squat'));
  const { effect } = afterAWorkout(proposal);
  await page.route(`/api/v1/changes/${made.id}`, (route) =>
    route.fulfill({ json: { ...made, effect } }),
  );
  await open(page, `/changes/${made.id}`);
  await expect(page.getByText(t('undo.plans'))).toBeVisible();
  await expectEffect(page, effect);
});

test("another account's change cannot be undone or found", async ({ page, openScreen }) => {
  const id = await openSkip(page, 'owns-what-can-be-undone');
  const other = await openScreen(390, 844);
  await signIn(other, 'wants-to-undo-it');
  await other.goto(`/changes/${id}`);
  await expect(other.getByRole('heading', { level: 1 })).toHaveText(t('change.notFound'));
  expect((await askAsAccount(other, 'POST', `/changes/${id}/undo`)).status()).toBe(404);
  expect((await readChange(page, id)).undone_by).toBeNull();
});

for (const width of [390, 1280]) {
  test(`undoing fits ${width} pixels, with controls that can be hit`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await openSkip(page, `measures-an-undo-${width}`);
    const measure = async () => {
      const all = page.locator('button, a, [role="button"], [role="article"]');
      const boxes = await all.evaluateAll((every) => every.map((e) => e.getBoundingClientRect()));
      for (const { left, right, height } of boxes) {
        expect(left).toBeGreaterThanOrEqual(0);
        expect(right).toBeLessThanOrEqual(width);
        expect(height).toBeGreaterThanOrEqual(48);
      }
    };
    await expect(button(page, 'undo.undo')).toBeInViewport({ ratio: 1 });
    await button(page, 'undo.undo').tap();
    await measure();
    await button(page, 'undo.confirm').tap();
    await expect(page.getByText(/^Undone by you, /)).toBeVisible();
    await expect(page.getByText(t('change.finished'))).toBeVisible();
    await measure();
  });
}
