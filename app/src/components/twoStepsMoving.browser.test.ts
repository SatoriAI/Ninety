import { expect, type Locator, type Page } from '@playwright/test';

import type { components } from '@/api/schema';
import { t } from '@/i18n/t';

import {
  acceptDirectly,
  acceptSkip,
  proposeSamples,
  setDirectly,
  startProgram,
  train,
} from '../../browser-tests/asAccount';
import { answerFor, connectDirectly, HOSTED, storeRequest } from '../../browser-tests/assistants';
import { signIn } from '../../browser-tests/signIn';
import { test } from '../../browser-tests/test';

type Proposal = components['schemas']['Proposal'];

/** One gesture must not make both steps while the page moves under it. */

const WIDTHS = [320, 390, 768, 1280];
const GAPS = [0, 130, 350, 650];
const HANDS = {
  mouse: async (page: Page, x: number, y: number) => page.mouse.click(x, y),
  touch: async (page: Page, x: number, y: number) => page.touchscreen.tap(x, y),
};
type Hand = keyof typeof HANDS;
const EACH_HAND: Hand[] = ['mouse', 'touch'];

const REFUSED = { detail: 'Later.', codes: ['rate_limited'], fields: {} };

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });

const ACTIONS = [
  {
    what: 'accepting',
    first: t('accept.accept'),
    keep: t('accept.notNow'),
    confirm: t('accept.confirm'),
    sends: '**/api/v1/proposals/*/accept',
    open: async (page: Page) => page.goto(`/proposals/${(await proposeSamples(page)).id}`),
    done: (page: Page) => expect(page.getByText(t('proposalState.applied'))).toBeVisible(),
  },
  {
    what: 'rejecting',
    first: t('proposal.reject'),
    keep: t('proposal.keep'),
    confirm: t('proposal.rejectConfirm'),
    sends: '**/api/v1/proposals/*/reject',
    open: async (page: Page) => page.goto(`/proposals/${(await proposeSamples(page)).id}`),
    done: (page: Page) => expect(page.getByText(t('proposalState.rejected'))).toBeVisible(),
  },
  {
    what: 'signing out everywhere',
    first: t('home.signOutEverywhere'),
    keep: t('home.staySignedIn'),
    confirm: t('home.signOutEverywhereConfirm'),
    sends: '**/api/v1/sessions',
    open: async () => {},
    done: (page: Page) => expect(page).toHaveURL('/sign-in'),
  },
  {
    what: 'undoing',
    first: t('undo.undo'),
    keep: t('undo.keep'),
    confirm: t('undo.confirm'),
    sends: '**/api/v1/changes/*/undo',
    open: async (page: Page) => {
      await startProgram(page);
      await page.goto(`/changes/${await acceptSkip(page, 'squat')}`);
    },
    done: (page: Page) => expect(page.getByText(/^Undone by you, /)).toBeVisible(),
  },
  {
    what: 'turning on automatic mode',
    first: t('automatic.turnOn'),
    keep: t('automatic.keep'),
    confirm: t('automatic.confirm'),
    sends: '**/api/v1/settings',
    open: openSettings,
    done: (page: Page) => expect(page.getByText(t('automatic.on'))).toBeVisible(),
  },
  {
    what: 'turning on assistant writes',
    first: t('mcp_writes.turnOn'),
    keep: t('mcp_writes.keep'),
    confirm: t('mcp_writes.confirm'),
    sends: '**/api/v1/settings',
    open: openSettings,
    done: (page: Page) => expect(page.getByText(t('mcp_writes.on'))).toBeVisible(),
  },
  {
    what: 'deleting the account',
    first: t('delete.delete'),
    keep: t('delete.keep'),
    confirm: t('delete.confirm'),
    sends: '**/api/v1/account',
    open: openSettings,
    done: (page: Page) => expect(page.getByText(t('signIn.deleted'))).toBeVisible(),
  },
  {
    what: 'recalculating',
    first: t('recalculate.act'),
    keep: t('recalculate.keep'),
    confirm: t('recalculate.confirm'),
    sends: '**/api/v1/recalculations',
    open: openHeldWorkout,
    done: (page: Page) => expect(page.getByText(/^Judged again, /)).toBeVisible(),
  },
  {
    what: 'simulating',
    first: t('simulate.act'),
    keep: t('simulate.keep'),
    confirm: t('simulate.confirm'),
    sends: '**/api/v1/demo/workouts',
    open: openSimulation,
    done: (page: Page) => expect(page).toHaveURL(/\/workouts\/\d+$/),
  },
  {
    what: 'approving an assistant',
    first: t('connect.approve'),
    keep: t('connect.keep'),
    confirm: t('connect.confirm'),
    sends: '**/api/v1/assistant-requests/decision',
    open: async (page: Page) => {
      await answerFor(page, HOSTED);
      await page.goto(`/connect#request=${await storeRequest(page)}`);
    },
    done: (page: Page) => expect(page.getByText('Back at the assistant')).toBeVisible(),
  },
  {
    what: 'ending the access of an assistant',
    first: t('assistants.end'),
    keep: t('assistants.keep'),
    confirm: t('assistants.confirm'),
    sends: '**/api/v1/assistants/*',
    open: async (page: Page) => {
      await connectDirectly(page);
      await page.goto('/settings/assistants');
    },
    done: (page: Page) => expect(page.getByText(t('assistants.none'))).toBeVisible(),
  },
];

async function openHeldWorkout(page: Page) {
  await startProgram(page);
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await setDirectly(page, { automatic: true });
  await page.goto(`/workouts/${id}`);
}

async function openSimulation(page: Page) {
  await startProgram(page);
  await setDirectly(page, { automatic: true });
  await page.goto('/workouts');
}

async function openSettings(page: Page) {
  await page.getByRole('link', { name: t('home.settingsLink') }).tap();
}

/** Refuses and counts what is sent, until `allow`. A refusal keeps the page for the next gesture. */
async function countSent(page: Page, path: string) {
  let sent = 0;
  let isAllowed = false;
  await page.route(path, async (route) => {
    // The settings are read at the address where they are changed.
    if (route.request().method() === 'GET') return route.continue();
    sent += 1;
    // Not a lost answer: after that, what an assistant asked for is not offered again.
    return isAllowed ? route.continue() : route.fulfill({ status: 429, json: REFUSED });
  });
  return { sent: () => sent, allow: () => void (isAllowed = true) };
}

async function centre(element: Locator) {
  const box = await element.boundingBox();
  if (!box) throw new Error('There is nothing to press.');
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

const isUnder = async (element: Locator, { x, y }: { x: number; y: number }) => {
  const box = await element.boundingBox();
  if (!box) return false;
  return x >= box.x && x <= box.x + box.width && y >= box.y && y <= box.y + box.height;
};

const wait = (page: Page, milliseconds: number) =>
  milliseconds > 0 ? page.waitForTimeout(milliseconds) : Promise.resolve();

for (const { what, first, keep, confirm, sends, open, done } of ACTIONS) {
  for (const hand of EACH_HAND) {
    test(`${what} by ${hand}, at every width: whatever moves the acting button under the hand, no double or triple press sends`, async ({
      openScreen,
    }) => {
      test.setTimeout(90_000);
      const atWidth = async (width: number) => {
        const page = await openScreen(width, 844);
        await page.clock.install();
        await signIn(page, `${what}-${width}-${hand}-moving`.replaceAll(' ', '-'));
        await open(page);
        const { sent, allow } = await countSent(page, sends);
        for (const times of [2, 3]) {
          for (const gap of GAPS) {
            await button(page, first).scrollIntoViewIfNeeded();
            const at = await centre(button(page, first));
            // The worst that a page can do: what stood above goes away with the first press, and
            // the acting button comes to lie exactly where the hand is.
            await page.evaluate(
              ({ y, name }) => {
                const bring = new MutationObserver(() => {
                  const acts = [...document.querySelectorAll<HTMLElement>('[role="button"]')].find(
                    (one) => one.textContent === name,
                  );
                  if (!acts || acts.style.transform) return;
                  const box = acts.getBoundingClientRect();
                  acts.style.transform = `translateY(${y - box.y - box.height / 2}px)`;
                  acts.style.zIndex = '1';
                });
                bring.observe(document.body, { childList: true, subtree: true });
              },
              { ...at, name: confirm },
            );
            for (let press = 1; press <= times; press += 1) {
              await HANDS[hand](page, at.x, at.y);
              if (press < times) await wait(page, gap);
            }
            await expect(button(page, confirm)).toBeVisible();
            expect(await isUnder(button(page, confirm), at)).toBe(true);
            await page.waitForTimeout(150);
            expect(sent(), `${width} px, ${times} presses ${gap} ms apart`).toBe(0);
            await button(page, keep).evaluate((element: HTMLElement) => element.click());
            await expect(button(page, first)).toBeEnabled();
          }
        }
        allow();
        await page.reload();
        await expect(button(page, first)).toBeEnabled();
        // The wait is one second, and looking at it can take this machine longer.
        await stopClock(page);
        await button(page, first).tap();
        await expect(page.getByText(t('twoSteps.wait'))).toBeVisible();
        await expect(button(page, confirm)).toHaveAccessibleDescription(t('twoSteps.wait'));
        await expect(button(page, confirm)).toBeDisabled();
        await page.clock.runFor(1_000);
        await expect(page.getByText(t('twoSteps.ready'))).toBeVisible();
        await page.clock.resume();
        await button(page, confirm).scrollIntoViewIfNeeded();
        const at = await centre(button(page, confirm));
        await HANDS[hand](page, at.x, at.y);
        await done(page);
        expect(sent()).toBe(1);
      };
      await Promise.all(WIDTHS.map(atWidth));
    });
  }
}

/** The effect is calculated again while the proposal is open, and the notice is on the screen. */
async function openChanged(page: Page) {
  const proposal: Proposal = await proposeSamples(page);
  await page.goto(`/proposals/${proposal.id}`);
  await expect(button(page, t('accept.accept'))).toBeEnabled();
  const [lift, ...others] = proposal.effect.tracks;
  if (!lift) throw new Error('The API proposed no lifts.');
  const training_max = { ...lift.after.training_max, explanation: 'TM, calculated again' };
  const tracks = [{ ...lift, after: { ...lift.after, training_max } }, ...others];
  const changed = { ...proposal, effect: { ...proposal.effect, tracks } };
  await page.route(`/api/v1/proposals/${proposal.id}`, (route) => route.fulfill({ json: changed }));
  await readAgain(page);
  await expect(page.getByText(t('accept.changed'))).toBeVisible();
}

/** What the browser says when somebody comes back to the tab, which reads everything again. */
const readAgain = (page: Page) =>
  page.evaluate(() => void window.dispatchEvent(new Event('visibilitychange')));

for (const { what, first, keep, confirm, sends } of ACTIONS.slice(0, 2)) {
  test(`${what}, at every width: the notice of a changed effect stays, and a double press sends nothing`, async ({
    openScreen,
  }) => {
    test.setTimeout(60_000);
    const atWidth = async (width: number) => {
      const page = await openScreen(width, 844);
      await signIn(page, `${what}-${width}-after-the-notice`);
      const { sent } = await countSent(page, sends);
      await openChanged(page);
      for (const hand of EACH_HAND) {
        for (const gap of GAPS) {
          const at = await centre(button(page, first));
          await HANDS[hand](page, at.x, at.y);
          await expect(button(page, keep)).toBeVisible();
          // Nothing above the buttons has changed its height.
          expect(await centre(button(page, keep))).toEqual(at);
          await expect(page.getByText(t('accept.changed'))).toBeVisible();
          await wait(page, gap);
          await HANDS[hand](page, at.x, at.y);
          await page.waitForTimeout(150);
          expect(sent(), `${width} px, ${hand}, ${gap} ms`).toBe(0);
          await expect(button(page, confirm)).toHaveCount(0);
        }
      }
    };
    await Promise.all(WIDTHS.map(atWidth));
  });
}

test('signing out everywhere, at every width: near the bottom edge nothing scrolls, and a double press sends nothing', async ({
  openScreen,
}) => {
  test.setTimeout(90_000);
  const atWidth = async (width: number) => {
    const page = await openScreen(width, width === 320 ? 568 : 844);
    await signIn(page, `signs-out-at-the-edge-${width}`);
    await acceptDirectly(page, (await proposeSamples(page)).id);
    await page.reload();
    const first = button(page, t('home.signOutEverywhere'));
    const keep = button(page, t('home.staySignedIn'));
    await expect(page.getByText('Squat: in Hevy')).toBeVisible();
    await expect(page.getByText(t('home.noPending'))).toBeVisible();
    const { sent } = await countSent(page, '**/api/v1/sessions');
    for (const above of [0, 20, 40]) {
      for (const hand of EACH_HAND) {
        for (const gap of [130, 350]) {
          // The lower edge of the button stands this far above the lower edge of the screen.
          await first.evaluate((element, distance) => {
            let scrolls = element.parentElement;
            while (scrolls && scrolls.scrollHeight <= scrolls.clientHeight + 1)
              scrolls = scrolls.parentElement;
            const edge = element.getBoundingClientRect().bottom;
            scrolls?.scrollBy(0, edge - innerHeight + distance);
          }, above);
          const at = await centre(first);
          await HANDS[hand](page, at.x, at.y);
          await expect(keep).toBeVisible();
          expect(await centre(keep)).toEqual(at);
          await wait(page, gap);
          await HANDS[hand](page, at.x, at.y);
          await page.waitForTimeout(150);
          expect(sent(), `${width} px, ${above} px above, ${hand}, ${gap} ms`).toBe(0);
          await expect(first).toBeVisible();
        }
      }
    }
  };
  await Promise.all(WIDTHS.map(atWidth));
});

for (const hand of EACH_HAND) {
  test(`a row that a read takes away between two presses by ${hand} does not sign out everywhere`, async ({
    page,
  }) => {
    await signIn(page, `loses-a-row-by-${hand}`);
    await proposeSamples(page);
    await page.reload();
    const row = page.getByRole('link', { name: /^New program: Waiting/ });
    await expect(row).toBeVisible();
    const { sent, allow } = await countSent(page, '**/api/v1/sessions');
    const confirm = button(page, t('home.signOutEverywhereConfirm'));
    await page.route('/api/v1/proposals?**', (route) =>
      route.fulfill({ json: { items: [], next_cursor: null } }),
    );
    const at = await centre(button(page, t('home.signOutEverywhere')));
    await HANDS[hand](page, at.x, at.y);
    await readAgain(page);
    await expect(row).toHaveCount(0);
    expect(await isUnder(confirm, at)).toBe(true);
    await HANDS[hand](page, at.x, at.y);
    await HANDS[hand](page, at.x, at.y);
    await page.waitForTimeout(300);
    expect(sent()).toBe(0);
    allow();
    await confirm.tap();
    await expect(page).toHaveURL('/sign-in');
  });
}

test('a press held down through the wait does nothing when it ends', async ({ page }) => {
  await signIn(page, 'holds-the-press');
  const { sent } = await countSent(page, '**/api/v1/sessions');
  await button(page, t('home.signOutEverywhere')).tap();
  const { x, y } = await centre(button(page, t('home.signOutEverywhereConfirm')));
  await page.mouse.move(x, y);
  await page.mouse.down();
  await expect(page.getByText(t('twoSteps.ready'))).toBeVisible();
  await page.mouse.up();
  await page.waitForTimeout(300);
  expect(sent()).toBe(0);
});

test('a double press on the acting button sends once, also when the refusal is quick', async ({
  page,
}) => {
  await signIn(page, 'confirms-twice');
  const { sent } = await countSent(page, '**/api/v1/proposals/*/reject');
  await page.goto(`/proposals/${(await proposeSamples(page)).id}`);
  await button(page, t('proposal.reject')).tap();
  const confirm = button(page, t('proposal.rejectConfirm'));
  await expect(confirm).toBeEnabled();
  const { x, y } = await centre(confirm);
  await page.mouse.click(x, y);
  await expect(page.getByRole('alert')).toBeVisible();
  await page.mouse.click(x, y);
  await page.waitForTimeout(300);
  expect(sent()).toBe(1);
  await confirm.tap();
  await expect.poll(sent).toBe(2);
});

test('the keyboard and a click without a pointer do not wait', async ({ page }) => {
  await signIn(page, 'needs-no-wait');
  const { sent } = await countSent(page, '**/api/v1/proposals/*/reject');
  await page.goto(`/proposals/${(await proposeSamples(page)).id}`);
  const confirm = button(page, t('proposal.rejectConfirm'));
  await button(page, t('proposal.reject')).tap();
  await expect(page.getByText(t('twoSteps.wait'))).toBeVisible();
  await confirm.focus();
  await page.keyboard.press('Enter');
  await expect.poll(sent).toBe(1);
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByText(t('twoSteps.wait'))).toBeVisible();
  await confirm.dispatchEvent('click', { detail: 0 });
  await expect.poll(sent).toBe(2);
  await expect(page.getByText(t('twoSteps.wait'))).toBeVisible();
  await confirm.focus();
  await page.keyboard.press('Space');
  await expect.poll(sent).toBe(3);
});

for (const hand of EACH_HAND) {
  test(`the second half of a double press by ${hand} does not sign out when the page moves`, async ({
    page,
  }) => {
    await page.clock.install();
    await signIn(page, `is-moved-over-sign-out-by-${hand}`);
    const { sent, allow } = await countSent(page, '**/api/v1/session');
    const signOut = button(page, t('home.signOut'));
    await expect(signOut).toBeEnabled();
    await stopClock(page);
    for (const gap of [0, 130, 350, 490]) {
      const at = await centre(button(page, t('home.signOutEverywhere')));
      await HANDS[hand](page, at.x, at.y);
      // A row that a read adds above moves everything down by as much as the buttons are apart.
      const whole = signOut.locator('..');
      await whole.evaluate((element: HTMLElement, y) => {
        const box = element.getBoundingClientRect();
        element.style.transform = `translateY(${y - box.y - box.height / 2}px)`;
        element.style.zIndex = '1';
      }, at.y);
      // The box alone does not say what a press would hit.
      const hit = await page.evaluate(
        ({ x, y }) => document.elementFromPoint(x, y)?.closest('button')?.textContent,
        at,
      );
      expect(hit).toBe(t('home.signOut'));
      await page.clock.runFor(gap);
      await HANDS[hand](page, at.x, at.y);
      await page.waitForTimeout(150);
      expect(sent(), `${gap} ms`).toBe(0);
      await expect(page.getByText(t('home.signOutIgnored'))).toBeVisible();
      await whole.evaluate((element: HTMLElement) => {
        element.style.transform = '';
        element.style.zIndex = '';
      });
      await button(page, t('home.staySignedIn')).evaluate((element: HTMLElement) =>
        element.click(),
      );
      await page.clock.runFor(1_000);
    }
    await page.clock.resume();
    allow();
    await signOut.tap();
    await expect(page).toHaveURL('/sign-in');
  });
}

test('a double press on the way to the home page does not sign out there', async ({ page }) => {
  await page.clock.install();
  await signIn(page, 'arrives-in-a-hurry');
  // Opened anew, so that the home page is not there when its link is pressed.
  await page.goto('/proposals');
  const link = page.getByRole('link', { name: t('proposals.homeLink') });
  await expect(link).toBeVisible();
  await stopClock(page);
  await link.tap();
  const signOut = button(page, t('home.signOut'));
  // Reading the home page takes as long as it takes, but for the page it is 400 ms at most.
  for (let step = 0; step < 40 && !(await signOut.isVisible()); step += 1) {
    await page.waitForTimeout(100);
    await page.clock.runFor(10);
  }
  await expect(signOut).toBeVisible();
  const { x, y } = await centre(signOut);
  await page.mouse.click(x, y);
  await expect(page.getByText(t('home.signOutIgnored'))).toBeVisible();
  await page.clock.resume();
  await expect(page).toHaveURL('/');
  await expect(signOut).toBeVisible();
});

test('early presses on "Sign out" do not keep it waiting', async ({ page }) => {
  await page.clock.install();
  await signIn(page, 'taps-after-a-scroll');
  const { sent } = await countSent(page, '**/api/v1/session');
  const signOut = button(page, t('home.signOut'));
  await expect(signOut).toBeEnabled();
  await stopClock(page);
  const at = await centre(signOut);
  // The touch that scrolls begins somewhere else on the page.
  await page.touchscreen.tap(5, 5);
  for (const gap of [200, 200]) {
    await page.clock.runFor(gap);
    await page.touchscreen.tap(at.x, at.y);
    await expect(page.getByText(t('home.signOutIgnored'))).toBeVisible();
    expect(sent()).toBe(0);
  }
  await page.clock.runFor(200);
  await page.touchscreen.tap(at.x, at.y);
  await expect.poll(sent).toBe(1);
});

test('of many taps in a row on "Sign out", the first one signs out', async ({ page }) => {
  await signIn(page, 'taps-many-times');
  const { sent } = await countSent(page, '**/api/v1/session');
  await expect(button(page, t('home.signOut'))).toBeEnabled();
  const { x, y } = await centre(button(page, t('home.signOut')));
  await page.touchscreen.tap(x, y);
  await expect.poll(sent).toBe(1);
  await expect(page.getByText(t('home.signOutIgnored'))).toHaveCount(0);
});

/** From here on, time passes only when the test says so. */
async function stopClock(page: Page) {
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
}
