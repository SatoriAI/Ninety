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
import { comeBack } from '../../../browser-tests/comeBack';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

type Schemas = components['schemas'];

/**
 * A press lands on what is under the hand when it arrives, and not on what somebody saw. So nothing
 * that can be pressed may ever stand where an action that sends comes later, and an action never
 * moves. Here each screen is read in every order that matters, and every frame is looked at.
 */

const SENDS = (
  [
    'recalculate.act',
    'count.act',
    'dryRun.act',
    'simulate.act',
    'newWorkouts.act',
    'home.signOut',
    'home.signOutEverywhere',
    'signIn.continue',
    'automatic.turnOn',
    'automatic.turnOff',
    'mcp_writes.turnOn',
    'mcp_writes.turnOff',
    'paused.turnOn',
    'paused.turnOff',
    'delete.delete',
  ] as const
).map((key) => t(key));

type Seen = {
  name: string;
  isLink: boolean;
  x: number;
  y: number;
  width: number;
  height: number;
  at: number;
};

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
      const [name, isLink] = [control.textContent ?? '', control.tagName === 'A'];
      seen.push({ name, isLink, x, y, width, height, at: performance.now() });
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
async function findWrong(page: Page, links: string[]): Promise<string[]> {
  const seen = await page.evaluate(() => (window as unknown as { seen: Seen[] }).seen);
  const wrong: string[] = [];
  const kept = [
    ...SENDS.map((name) => [name, false] as const),
    ...links.map((name) => [name, true] as const),
  ];
  for (const [name, isLink] of kept) {
    const [first, ...later] = seen.filter((one) => one.name === name && one.isLink === isLink);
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

const PROGRAM = '/api/v1/program';
const SETTINGS = '/api/v1/settings';
const SESSION = '/api/v1/session';

type How = 'answer' | 'refuse';

/** Lets the reads be answered one after the other, or refuses one of them. */
async function direct(page: Page, reads: readonly string[]) {
  const gates = new Map(
    reads.map((path) => {
      const { promise: asked, resolve: ask } = Promise.withResolvers<void>();
      return [path, { asked, ask, ...Promise.withResolvers<How>() }] as const;
    }),
  );
  const handlers = [...gates].map(([path, gate]) => {
    const handle = async (route: Route) => {
      gate.ask();
      if ((await gate.promise) === 'answer') return route.fallback();
      const json = { detail: 'Later.', codes: ['rate_limited'], fields: {} };
      return route.fulfill({ status: 429, json });
    };
    return [path, handle] as const;
  });
  for (const [path, handle] of handlers) await page.route(path, handle);
  return {
    /** Once the page has asked for it. What comes of it is drawn before anything else is answered. */
    end: async (path: string, how: How) => {
      await gates.get(path)?.asked;
      gates.get(path)?.resolve(how);
      await page.waitForTimeout(100);
    },
    stop: async () => {
      for (const [path, handle] of handlers) await page.unroute(path, handle);
    },
  };
}

const inEveryOrder = (reads: readonly string[]): string[][] =>
  reads.length < 2
    ? [[...reads]]
    : reads.flatMap((one) =>
        inEveryOrder(reads.filter((other) => other !== one)).map((others) => [one, ...others]),
      );

type Walk = {
  where: string;
  /** What the page asks for before anything else, when there is such a read. */
  first?: string;
  reads: readonly string[];
  /** The reads without which no action is drawn. */
  needed: readonly string[];
  /** The actions that are there in the end. */
  actions: string[];
  /** The links that are there from the start. */
  links: string[];
};

/** Every order of the reads, and each read refused at first and answered later. */
async function walk(page: Page, { where, first, reads, needed, actions, links }: Walk) {
  const all = first ? [first, ...reads] : reads;
  const senders = page.getByRole('button', { name: new RegExp(`^(${SENDS.join('|')})$`) });
  for (const [refused, order] of [
    ...inEveryOrder(reads).map((turn) => [null, first ? [first, ...turn] : turn] as const),
    ...all.map((one) => [one, one === first ? [one] : all] as const),
  ]) {
    const what = `${where}, ${refused ? `${refused} refused` : order.join(' then ')}`;
    const reading = await direct(page, all);
    await page.goto(where, { waitUntil: 'commit' });
    const open = new Set(first ? [first, ...needed] : needed);
    for (const path of order) {
      if (open.size > 0) expect(await senders.count(), `${what}, before ${path}`).toBe(0);
      await reading.end(path, path === refused ? 'refuse' : 'answer');
      open.delete(path);
    }
    await reading.stop();
    if (refused !== null) {
      await comeBack(page, refused.split('?')[0] ?? refused);
      await page.waitForTimeout(400);
    }
    for (const name of actions) {
      // A list that did not know at first whether there is a form does not get one later.
      if (name === t('simulate.act') && refused === PROGRAM) continue;
      await expect(page.getByRole('button', { name, exact: true }), what).toBeVisible();
    }
    await page.waitForTimeout(60);
    expect(await findWrong(page, links), what).toEqual([]);
  }
}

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
    const links = [t('workout.listLink'), t('workout.homeLink')];
    await walk(page, {
      where: `/workouts/${undone.id}`,
      first: `/api/v1/workouts/${undone.id}`,
      reads: [PROGRAM, SETTINGS, `/api/v1/proposals/${undone.proposal_id}`],
      needed: [PROGRAM, SETTINGS],
      actions: [again, look],
      links,
    });
    await walk(page, {
      where: `/workouts/${freely.id}`,
      first: `/api/v1/workouts/${freely.id}`,
      reads: [PROGRAM, SETTINGS],
      needed: [PROGRAM, SETTINGS],
      actions: [again, count, look],
      links,
    });
    await walk(page, {
      where: '/workouts',
      reads: ['/api/v1/workouts', PROGRAM, SETTINGS],
      needed: ['/api/v1/workouts', PROGRAM, SETTINGS],
      actions: [t('newWorkouts.act'), simulate],
      links: [t('workouts.homeLink')],
    });
  });

  test(`${width} px: the home page, signing out and the settings keep every action in its place`, async ({
    page,
  }) => {
    test.setTimeout(120_000);
    await begin(page, 'reads-the-rest-in-every-order');
    await proposeSkip(page, 'squat');
    // Nothing on the home page acts, whatever moves there.
    await walk(page, {
      where: '/',
      reads: [SESSION, PROGRAM, '/api/v1/proposals?**', '/api/v1/workouts'],
      needed: [],
      actions: [],
      links: [],
    });
    const isOn = { automatic: true, mcp_writes: true, paused: true };
    for (const [settings, turn] of [
      [{}, 'turnOn'],
      [isOn, 'turnOff'],
    ] as const) {
      await setDirectly(page, settings);
      await walk(page, {
        where: '/settings',
        reads: [SETTINGS],
        needed: [SETTINGS],
        actions: [
          t(`automatic.${turn}`),
          t(`mcp_writes.${turn}`),
          t(`paused.${turn}`),
          t('delete.delete'),
        ],
        links: [t('settings.homeLink')],
      });
    }
    await page.route(SESSION, async (route) => {
      const session: Schemas['Session'] = await (await route.fetch()).json();
      const lost = { hevy: 'reconnect_required', deletion_at: '2027-01-23T12:00:00Z' };
      await route.fulfill({ json: { ...session, ...lost } });
    });
    await walk(page, {
      where: '/access',
      reads: [SESSION],
      needed: [],
      actions: [t('home.signOut'), t('home.signOutEverywhere'), t('signIn.continue')],
      links: [t('access.homeLink')],
    });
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
    await comeBack(page, `/api/v1/workouts/${id}`);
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
    await comeBack(page, PROGRAM);
    await expect(simulate).toHaveCount(0);
    isDemo.now = true;
    await comeBack(page, PROGRAM);
    await page.waitForTimeout(200);
    await expect(simulate).toHaveCount(0);
  });
}
