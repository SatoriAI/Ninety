import { expect, type Page, type Route } from '@playwright/test';

import type { components } from '@/api/schema';
import { t } from '@/i18n/t';

import {
  acceptSkip,
  proposeSkip,
  setDirectly,
  startProgram,
  train,
} from '../../browser-tests/asAccount';
import { connectDirectly, HOSTED, storeRequest } from '../../browser-tests/assistants';
import { comeBack } from '../../browser-tests/comeBack';
import { controlsOf, overlap } from '../../browser-tests/gestures';
import { signIn } from '../../browser-tests/signIn';
import { test } from '../../browser-tests/test';

/**
 * A second step must never open where something else could be pressed before the first press:
 * somebody who meant that would press what acts. Here every action that takes two steps is opened on
 * every screen, in each state in which the reads and a refused request can leave the screen.
 */

type Schemas = components['schemas'];

/** The first button of every action, the one that goes back, and the one that acts. */
const ACTIONS = (
  [
    ['accept.accept', 'accept.notNow', 'accept.confirm'],
    ['proposal.reject', 'proposal.keep', 'proposal.rejectConfirm'],
    ['undo.undo', 'undo.keep', 'undo.confirm'],
    ['home.signOutEverywhere', 'home.staySignedIn', 'home.signOutEverywhereConfirm'],
    ['automatic.turnOn', 'automatic.keep', 'automatic.confirm'],
    ['mcp_writes.turnOn', 'mcp_writes.keep', 'mcp_writes.confirm'],
    ['delete.delete', 'delete.keep', 'delete.confirm'],
    ['newWorkouts.act', 'newWorkouts.keep', 'newWorkouts.confirm'],
    ['simulate.act', 'simulate.keep', 'simulate.confirm'],
    ['recalculate.act', 'recalculate.keep', 'recalculate.confirm'],
    ['connect.approve', 'connect.keep', 'connect.confirm'],
    ['assistants.end', 'assistants.keep', 'assistants.confirm'],
  ] as const
).map(([first, keep, confirm]) => [t(first), t(keep), t(confirm)] as const);

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
/** Like a screen reader, which neither waits nor scrolls the page. */
const press = (page: Page, name: string, nth = 0) =>
  button(page, name)
    .nth(nth)
    .evaluate((element: HTMLElement) => element.click());

const refuse = (code: string) => (route: Route) =>
  route.fulfill({
    status: code === 'rate_limited' ? 429 : 403,
    json: { detail: 'Refused.', codes: [code], fields: {} },
  });

type Found = { opened: Set<string>; covered: Set<string> };

/** Opens every second step that is there, and notes what it covers. */
async function openEach(page: Page, state: string, found: Found) {
  for (const [first, keep, confirm] of ACTIONS) {
    const count = await button(page, first).count();
    for (let nth = 0; nth < count; nth += 1) {
      const before = await controlsOf(page);
      await press(page, first, nth);
      const acts = await button(page, confirm).boundingBox();
      if (!acts) throw new Error(`${state}: "${first}" has no second step.`);
      found.opened.add(first);
      for (const control of before)
        if (overlap(control, acts))
          found.covered.add(`${state}: "${confirm}" opens over "${control.name}"`);
      await press(page, keep);
      await expect(button(page, first)).toHaveCount(count);
    }
  }
}

/** Has every action refused once, which can put a sentence and a button below it, and opens it. */
async function openEachAfterRefusal(page: Page, state: string, found: Found) {
  const act = refuse('hevy_not_connected');
  const refuseWrites = (route: Route) => {
    const request = route.request();
    if (request.method() === 'GET' || request.url().endsWith('/lookup')) return route.fallback();
    return act(route);
  };
  await page.route('**/api/v1/**', refuseWrites);
  for (const [first, keep, confirm] of ACTIONS) {
    const count = await button(page, first).count();
    if (count === 0) continue;
    const alerts = await page.getByRole('alert').count();
    await press(page, first);
    await press(page, confirm);
    await expect(page.getByRole('alert')).toHaveCount(alerts + 1);
    await expect(button(page, keep)).toBeEnabled();
    await press(page, keep);
    await expect(button(page, first)).toHaveCount(count);
    await openEach(page, `${state}, "${first}" refused`, found);
    await page.reload();
    await expect(button(page, first)).toHaveCount(count);
    await page.waitForTimeout(400);
  }
  await page.unroute('**/api/v1/**', refuseWrites);
}

type Look = { where: string; reads: string[]; firsts: string[] };

async function lookAt(page: Page, { where, reads, firsts }: Look, found: Found) {
  const open = async () => {
    await page.goto('/status');
    await page.goto(where);
    await expect(page.locator('a, button, [role="button"]').first()).toBeVisible();
    // Every read has ended, and what came of it is drawn.
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(200);
  };
  await open();
  const opened = new Set<string>();
  const here = { ...found, opened };
  await openEach(page, where, here);
  expect([...opened], where).toEqual(expect.arrayContaining(firsts));
  await openEachAfterRefusal(page, where, here);
  for (const read of reads) {
    const refused = refuse('rate_limited');
    await page.route(read, refused);
    await open();
    await openEach(page, `${where}, ${read} refused`, here);
    await page.unroute(read, refused);
    await comeBack(page, read.split('?')[0] ?? read);
    await page.waitForTimeout(300);
    await openEach(page, `${where}, ${read} late`, here);
  }
}

const nothingCovered = (): Found => ({ opened: new Set(), covered: new Set() });

const SETTINGS = '/api/v1/settings';
const PROGRAM = '/api/v1/program';
const SESSION = '/api/v1/session';

for (const width of [320, 390, 1280]) {
  const begin = async (page: Page, user: string) => {
    await page.setViewportSize({ width, height: 844 });
    await signIn(page, `${user}-${width}`);
    await startProgram(page);
  };
  test(`${width} px: no second step of the account opens where something else was`, async ({
    page,
  }) => {
    test.setTimeout(180_000);
    await begin(page, 'opens-steps-of-the-account');
    const found = nothingCovered();
    await lookAt(
      page,
      {
        where: '/settings',
        reads: [SETTINGS],
        firsts: [t('automatic.turnOn'), t('mcp_writes.turnOn'), t('delete.delete')],
      },
      found,
    );
    await connectDirectly(page);
    await connectDirectly(page, { ...HOSTED, client_name: 'Another helper' });
    const assistants = {
      where: '/settings/assistants',
      reads: ['/api/v1/assistants'],
      firsts: [t('assistants.end')],
    };
    await lookAt(page, assistants, found);
    // As if there were more of them than one page.
    await page.route('/api/v1/assistants', async (route) => {
      const list: Schemas['AssistantPage'] = await (await route.fetch()).json();
      await route.fulfill({ json: { ...list, next_cursor: '1' } });
    });
    await lookAt(page, assistants, found);
    await page.goto(`/connect#request=${await storeRequest(page)}`);
    await expect(button(page, t('connect.approve'))).toBeEnabled();
    await openEach(page, '/connect', found);
    await openEachAfterRefusal(page, '/connect', found);
    const access = { where: '/access', reads: [SESSION], firsts: [t('home.signOutEverywhere')] };
    await lookAt(page, access, found);
    await page.route(SESSION, async (route) => {
      const session: Schemas['Session'] = await (await route.fetch()).json();
      const lost = { hevy: 'reconnect_required', deletion_at: '2027-01-23T12:00:00Z' };
      await route.fulfill({ json: { ...session, ...lost } });
    });
    await lookAt(page, access, found);
    expect([...found.covered]).toEqual([]);
  });

  test(`${width} px: no second step of the program opens where something else was`, async ({
    page,
  }) => {
    test.setTimeout(180_000);
    await begin(page, 'opens-steps-of-the-program');
    const found = nothingCovered();
    const { id: held } = await train(page, { lift: 'Squat', logged: 'one_set' });
    const { id: freely } = await train(page, { lift: 'Squat', freely: true });
    const change = await acceptSkip(page, 'squat');
    const { id: proposal } = await proposeSkip(page, 'deadlift');
    await setDirectly(page, { automatic: true });
    await lookAt(
      page,
      {
        where: `/proposals/${proposal}`,
        reads: [`/api/v1/proposals/${proposal}`],
        firsts: [t('accept.accept'), t('proposal.reject')],
      },
      found,
    );
    await lookAt(
      page,
      {
        where: `/changes/${change}`,
        reads: [`/api/v1/changes/${change}`, PROGRAM],
        firsts: [t('undo.undo')],
      },
      found,
    );
    await lookAt(
      page,
      {
        where: '/workouts',
        reads: ['/api/v1/workouts', PROGRAM, SETTINGS],
        firsts: [t('newWorkouts.act'), t('simulate.act')],
      },
      found,
    );
    for (const id of [held, freely])
      await lookAt(
        page,
        {
          where: `/workouts/${id}`,
          reads: [`/api/v1/workouts/${id}`, PROGRAM, SETTINGS],
          firsts: [t('recalculate.act')],
        },
        found,
      );
    expect([...found.covered]).toEqual([]);
  });
}
