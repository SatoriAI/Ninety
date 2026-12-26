import { expect, type Page, type Route } from '@playwright/test';

import type { components } from '@/api/schema';
import { t } from '@/i18n/t';

import {
  acceptDirectly,
  proposeSkip,
  setDirectly,
  startProgram,
  train,
  undoDirectly,
} from '../../../browser-tests/asAccount';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

type Schemas = components['schemas'];

/**
 * A press lands on what is under the hand when it arrives, and not on what somebody saw. So nothing
 * that can be pressed may ever stand where an action that sends comes later, and an action never
 * moves. Here both screens are read in every order that matters, and every frame is looked at.
 */

const SENDS = (['recalculate.act', 'count.act', 'dryRun.act', 'simulate.act'] as const).map((key) =>
  t(key),
);

type Seen = { name: string; x: number; y: number; width: number; height: number; at: number };

/** Runs in the page: notes where every control stands, each time that differs. */
function watchControls() {
  const seen: Seen[] = [];
  Object.assign(window, { seen });
  const last = new Map<Element, string>();
  function look() {
    for (const control of document.querySelectorAll('a, button, [role="button"], input')) {
      const { x, y, width, height } = control.getBoundingClientRect();
      const box = JSON.stringify([x, y, width, height, control.textContent]);
      if (width === 0 || last.get(control) === box) continue;
      last.set(control, box);
      seen.push({ name: control.textContent ?? '', x, y, width, height, at: performance.now() });
    }
    requestAnimationFrame(look);
  }
  requestAnimationFrame(look);
}

const overlaps = (one: Seen, other: Seen) =>
  one.x < other.x + other.width &&
  other.x < one.x + one.width &&
  one.y < other.y + other.height &&
  other.y < one.y + one.height;

/** What went wrong since the page was opened, in words. */
async function findWrong(page: Page): Promise<string[]> {
  const seen = await page.evaluate(() => (window as unknown as { seen: Seen[] }).seen);
  const wrong: string[] = [];
  for (const name of SENDS) {
    const [first, ...later] = seen.filter((one) => one.name === name);
    if (!first) continue;
    for (const one of later)
      if (one.y !== first.y || one.x !== first.x || one.height !== first.height)
        wrong.push(`"${name}" moved from ${first.y} to ${one.y}`);
    for (const other of seen)
      if (other.name !== name && other.at < first.at && overlaps(other, first))
        wrong.push(`"${name}" came where "${other.name}" was`);
  }
  return wrong;
}

/** Lets the reads be answered one after the other, or refuses one of them. */
async function direct(page: Page, reads: readonly string[]) {
  const gates = new Map(reads.map((path) => [path, Promise.withResolvers<'answer' | 'refuse'>()]));
  for (const [path, gate] of gates)
    await page.route(path, async (route: Route) => {
      const how = await gate.promise;
      if (how === 'answer') return route.continue();
      const json = { detail: 'Later.', codes: ['rate_limited'], fields: {} };
      return route.fulfill({ status: 429, json });
    });
  return {
    /** What comes of it is drawn before anything else is answered. */
    end: async (path: string, how: 'answer' | 'refuse') => {
      gates.get(path)?.resolve(how);
      // Some are asked for only when another was answered, so nobody waits for a response here.
      await page.waitForTimeout(100);
    },
    stop: () => page.unrouteAll({ behavior: 'ignoreErrors' }),
  };
}

const comeBack = (page: Page) =>
  page.evaluate(() => void window.dispatchEvent(new Event('visibilitychange')));

/** Each read once as the last one and once as the first, and once refused and answered later. */
async function walk(page: Page, where: string, reads: readonly string[], expected: string[]) {
  const inTurn = reads.flatMap((one) => {
    const others = reads.filter((other) => other !== one);
    return [
      [...others, one],
      [one, ...others.toReversed()],
    ];
  });
  for (const [refused, order] of [
    ...inTurn.map((turn) => [null, turn] as const),
    ...reads.map((one) => [one, reads] as const),
  ]) {
    const reading = await direct(page, reads);
    await page.goto(where, { waitUntil: 'commit' });
    for (const path of order) await reading.end(path, path === refused ? 'refuse' : 'answer');
    if (refused !== null) {
      await reading.stop();
      await comeBack(page);
      await page.waitForTimeout(400);
    }
    const what = `${where}, ${refused ? `${refused} refused` : order.join(' then ')}`;
    if (refused === null || !where.endsWith('workouts'))
      for (const name of expected)
        await expect(page.getByRole('button', { name, exact: true }), what).toBeVisible();
    await page.waitForTimeout(60);
    expect(await findWrong(page), what).toEqual([]);
    await reading.stop();
  }
}

const readsOf = (id: string) => [`/api/v1/workouts/${id}`, '/api/v1/program', '/api/v1/settings'];

for (const width of [390, 1280]) {
  const begin = async (page: Page, user: string) => {
    await page.setViewportSize({ width, height: 844 });
    await page.addInitScript(watchControls);
    await signIn(page, `${user}-${width}`);
    await startProgram(page);
  };

  test(`${width} px: whatever is read when, no action comes where something else was`, async ({
    page,
  }) => {
    test.setTimeout(120_000);
    await begin(page, 'reads-in-every-order');
    const undone = await train(page, { lift: 'Squat' });
    const { change_id } = await acceptDirectly(page, undone.proposal_id ?? '');
    await undoDirectly(page, change_id ?? '');
    const freely = await train(page, { lift: 'Bench', freely: true });
    const [look, count, again, simulate] = [
      t('dryRun.act'),
      t('count.act'),
      t('recalculate.act'),
      t('simulate.act'),
    ];
    await walk(
      page,
      `/workouts/${undone.id}`,
      [...readsOf(undone.id), `/api/v1/proposals/${undone.proposal_id}`],
      [again, look],
    );
    await walk(page, `/workouts/${freely.id}`, readsOf(freely.id), [again, count, look]);
    await walk(
      page,
      '/workouts',
      ['/api/v1/workouts', '/api/v1/program', '/api/v1/settings'],
      [simulate],
    );
  });

  test(`${width} px: what is read again puts no action where something else was`, async ({
    page,
  }) => {
    await begin(page, 'reads-again');
    const { id } = await train(page, { lift: 'Bench', freely: true });
    await page.goto(`/workouts/${id}`);
    await expect(page.getByRole('button', { name: t('count.act') })).toBeVisible();
    // The actions go, and come back only when they are asked for.
    await setDirectly(page, { paused: true });
    await comeBack(page);
    const show = page.getByRole('button', { name: t('workout.showActions') });
    await expect(show).toBeVisible();
    await page.evaluate(() => void (window as unknown as { seen: Seen[] }).seen.splice(0));
    await page.waitForTimeout(100);
    const before = await show.boundingBox();
    await show.tap();
    const count = page.getByRole('button', { name: t('count.act') });
    await expect(count).toBeVisible();
    const after = await count.boundingBox();
    if (!before || !after) throw new Error('A button is missing.');
    expect(after.y).toBeGreaterThan(before.y + before.height);

    // A program that stops being a demo takes the form away, and one that is a demo again puts none
    // where the rows are.
    await setDirectly(page, { paused: false });
    await proposeSkip(page, 'squat');
    const isDemo = { now: true };
    await page.route('/api/v1/program', async (route) => {
      const answer = await route.fetch();
      const program: Schemas['Program'] = await answer.json();
      await route.fulfill({ json: { ...program, demo: isDemo.now } });
    });
    await page.goto('/workouts');
    const simulate = page.getByRole('button', { name: t('simulate.act') });
    await expect(simulate).toBeVisible();
    isDemo.now = false;
    await comeBack(page);
    await expect(simulate).toHaveCount(0);
    isDemo.now = true;
    const isRead = page.waitForResponse('/api/v1/program');
    await comeBack(page);
    await isRead;
    await page.waitForTimeout(200);
    await expect(simulate).toHaveCount(0);
  });
}
