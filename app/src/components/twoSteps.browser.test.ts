import { expect, type Page } from '@playwright/test';

import { t } from '@/i18n/t';

import {
  acceptSkip,
  proposeSamples,
  setDirectly,
  startProgram,
  train,
} from '../../browser-tests/asAccount';
import { answerFor, connectDirectly, HOSTED, storeRequest } from '../../browser-tests/assistants';
import { expectApart, GESTURES } from '../../browser-tests/gestures';
import { signIn } from '../../browser-tests/signIn';
import { test } from '../../browser-tests/test';

const REFUSED = { detail: 'Later.', codes: ['rate_limited'], fields: {} };
const ASSISTANT = { name: HOSTED.client_name, host: 'assistant.test' };

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });

/** Every action of the app that takes two steps. A new one belongs here. */
const ACTIONS = [
  {
    what: 'accepting',
    label: t('accept.firstStep'),
    question: t('accept.secondStep'),
    first: t('accept.accept'),
    keep: t('accept.notNow'),
    confirm: t('accept.confirm'),
    sends: /\/api\/v1\/proposals\/\d+\/accept$/,
    open: openProposal,
    done: (page: Page) => expect(page.getByText(t('proposalState.applied'))).toBeVisible(),
  },
  {
    what: 'rejecting',
    label: t('accept.firstStep'),
    question: t('proposal.rejectStep'),
    first: t('proposal.reject'),
    keep: t('proposal.keep'),
    confirm: t('proposal.rejectConfirm'),
    sends: /\/api\/v1\/proposals\/\d+\/reject$/,
    open: openProposal,
    done: (page: Page) => expect(page.getByText(t('proposalState.rejected'))).toBeVisible(),
  },
  {
    what: 'signing out everywhere',
    label: t('home.signOutEverywhere'),
    question: t('home.signOutEverywhereStep'),
    first: t('home.signOutEverywhere'),
    keep: t('home.staySignedIn'),
    confirm: t('home.signOutEverywhereConfirm'),
    sends: /\/api\/v1\/sessions$/,
    open: async (page: Page) => page.goto('/access'),
    done: (page: Page) => expect(page).toHaveURL('/sign-in'),
  },
  {
    what: 'undoing',
    label: t('undo.undo'),
    question: t('undo.step'),
    first: t('undo.undo'),
    keep: t('undo.keep'),
    confirm: t('undo.confirm'),
    sends: /\/api\/v1\/changes\/\d+\/undo$/,
    open: async (page: Page) => {
      await startProgram(page);
      await page.goto(`/changes/${await acceptSkip(page, 'squat')}`);
    },
    done: (page: Page) => expect(page.getByText(/^Undone by you, /)).toBeVisible(),
  },
  {
    what: 'turning on automatic mode',
    label: t('automatic.turnOn'),
    question: t('automatic.step'),
    first: t('automatic.turnOn'),
    keep: t('automatic.keep'),
    confirm: t('automatic.confirm'),
    sends: /\/api\/v1\/settings$/,
    open: openSettings,
    done: (page: Page) => expect(page.getByText(t('automatic.on'))).toBeVisible(),
  },
  {
    what: 'turning on assistant writes',
    label: t('mcp_writes.turnOn'),
    question: t('mcp_writes.step'),
    first: t('mcp_writes.turnOn'),
    keep: t('mcp_writes.keep'),
    confirm: t('mcp_writes.confirm'),
    sends: /\/api\/v1\/settings$/,
    open: openSettings,
    done: (page: Page) => expect(page.getByText(t('mcp_writes.on'))).toBeVisible(),
  },
  {
    what: 'deleting the account',
    label: t('delete.delete'),
    question: t('delete.step'),
    first: t('delete.delete'),
    keep: t('delete.keep'),
    confirm: t('delete.confirm'),
    sends: /\/api\/v1\/account$/,
    open: openSettings,
    done: (page: Page) => expect(page.getByText(t('signIn.deleted'))).toBeVisible(),
  },
  {
    what: 'recalculating',
    label: t('recalculate.act'),
    question: t('recalculate.step'),
    first: t('recalculate.act'),
    keep: t('recalculate.keep'),
    confirm: t('recalculate.confirm'),
    sends: /\/api\/v1\/recalculations$/,
    open: openHeldWorkout,
    done: (page: Page) => expect(page.getByText(/^Judged again, /)).toBeVisible(),
  },
  {
    what: 'simulating',
    label: t('simulate.act'),
    question: t('simulate.step'),
    first: t('simulate.act'),
    keep: t('simulate.keep'),
    confirm: t('simulate.confirm'),
    sends: /\/api\/v1\/demo\/workouts$/,
    open: openAutomaticWorkouts,
    done: (page: Page) => expect(page).toHaveURL(/\/workouts\/\d+$/),
  },
  {
    what: 'approving an assistant',
    label: t('connect.approve'),
    question: t('connect.step'),
    first: t('connect.approve'),
    keep: t('connect.keep'),
    confirm: t('connect.confirm'),
    sends: /\/api\/v1\/assistant-requests\/decision$/,
    open: async (page: Page) => {
      await answerFor(page, HOSTED);
      await page.goto(`/connect#request=${await storeRequest(page)}`);
    },
    done: (page: Page) => expect(page.getByText('Back at the assistant')).toBeVisible(),
  },
  {
    what: 'ending the access of an assistant',
    label: t('assistants.access', ASSISTANT),
    question: t('assistants.step', ASSISTANT),
    first: t('assistants.end'),
    keep: t('assistants.keep'),
    confirm: t('assistants.confirm'),
    sends: /\/api\/v1\/assistants\/\d+$/,
    open: async (page: Page) => {
      await connectDirectly(page);
      await page.goto('/settings/assistants');
    },
    done: (page: Page) => expect(page.getByText(t('assistants.none'))).toBeVisible(),
  },
  {
    what: 'looking for new workouts',
    label: t('newWorkouts.act'),
    question: t('newWorkouts.step'),
    first: t('newWorkouts.act'),
    keep: t('newWorkouts.keep'),
    confirm: t('newWorkouts.confirm'),
    sends: /\/api\/v1\/recalculations$/,
    open: openAutomaticWorkouts,
    done: (page: Page) => expect(page.getByText(/^Nothing new, /)).toBeVisible(),
  },
];

async function openHeldWorkout(page: Page) {
  await startProgram(page);
  const { id } = await train(page, { lift: 'Squat', logged: 'one_set' });
  await setDirectly(page, { automatic: true });
  await page.goto(`/workouts/${id}`);
}

async function openAutomaticWorkouts(page: Page) {
  await startProgram(page);
  await setDirectly(page, { automatic: true });
  await page.goto('/workouts');
}

async function openSettings(page: Page) {
  await page.getByRole('link', { name: t('home.settingsLink') }).tap();
}

async function openProposal(page: Page) {
  const { id } = await proposeSamples(page);
  await page.goto(`/proposals/${id}`);
}

for (const { what, label, question, first, keep, confirm, sends, open, done } of ACTIONS) {
  const start = async (page: Page, user: string) => {
    const sent: string[] = [];
    page.on('request', (request) => {
      // The settings are read at the address where they are changed.
      if (sends.test(request.url()) && request.method() !== 'GET') sent.push(request.method());
    });
    await signIn(page, `${what} ${user}`.replaceAll(' ', '-'));
    await open(page);
    await expect(button(page, first)).toBeEnabled();
    return sent;
  };

  test(`${what}: no gesture on the first step sends, and one on purpose does`, async ({ page }) => {
    test.setTimeout(60_000);
    const sent = await start(page, 'gestures');
    for (const [gesture, press] of GESTURES) {
      await test.step(gesture, async () => {
        // Opened anew, so that every gesture finds the first step.
        await page.reload();
        await expect(button(page, first)).toBeEnabled();
        await button(page, first).scrollIntoViewIfNeeded();
        await press(page, button(page, first));
        // Longer than any request takes to leave.
        await page.waitForTimeout(500);
        expect(sent).toEqual([]);
        // Whatever step the gesture ended at, a person can still go on on purpose.
        if (await button(page, first).isVisible()) await button(page, first).tap();
        await expect(button(page, confirm)).toBeEnabled();
      });
    }
    await button(page, confirm).tap();
    await done(page);
    expect(sent).toHaveLength(1);
  });

  test(`${what}: the button that acts stands where no button was`, async ({ page }) => {
    await start(page, 'is measured');
    await expectApart(page, button(page, first), button(page, keep), button(page, confirm));
  });

  test(`${what}: a click that did not begin on the button does nothing, a screen reader's does`, async ({
    page,
  }) => {
    const sent = await start(page, 'is clicked');
    await button(page, first).tap();
    await expect(button(page, confirm)).toBeEnabled();
    const click = (detail: number) => button(page, confirm).dispatchEvent('click', { detail });
    await click(1);
    await page.waitForTimeout(300);
    expect(sent).toEqual([]);
    await click(0);
    await done(page);
    expect(sent).toHaveLength(1);
  });

  test(`${what}: from the keyboard, a held key sends nothing and the focus stays with the steps`, async ({
    page,
  }) => {
    const sent = await start(page, 'is typed');
    let isHeldBack = true;
    // Not a lost answer: after that, what an assistant asked for is not offered again.
    await page.route(sends, (route) =>
      // The settings are read at the address where they are changed.
      isHeldBack && route.request().method() !== 'GET'
        ? route.fulfill({ status: 429, json: REFUSED })
        : route.continue(),
    );
    const group = page
      .getByRole('group', { name: question })
      .or(page.getByRole('group', { name: label, exact: true }));
    await button(page, first).focus();
    for (let repeated = 0; repeated < 5; repeated += 1) await page.keyboard.down('Enter');
    await page.keyboard.up('Enter');
    await expect(group).toBeFocused();
    await page.keyboard.press('Tab');
    expect(sent).toEqual([]);
    await button(page, confirm).focus();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('alert')).toBeVisible();
    // Disabled while it waited, the button could not hold the focus.
    await expect(group).toBeFocused();
    isHeldBack = false;
    await button(page, confirm).focus();
    await page.keyboard.press('Space');
    await done(page);
  });
}
