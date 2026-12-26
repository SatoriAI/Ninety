import { expect, type Page, type Route } from '@playwright/test';

import type { components } from '@/api/schema';
import { t, type MessageKey } from '@/i18n/t';

import {
  answerFor,
  exchangeCode,
  HOSTED,
  LOOPBACK,
  readAssistants,
  storeRequest,
} from '../../../browser-tests/assistants';
import { expectApart, GESTURES } from '../../../browser-tests/gestures';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

type Request = components['schemas']['AssistantRequest'];

const LOOKUP = '/api/v1/assistant-requests/lookup';
const DECISION = '/api/v1/assistant-requests/decision';
const KEY = 'ninety.connect';

const button = (page: Page, key: MessageKey) =>
  page.getByRole('button', { name: t(key), exact: true });
const heading = (page: Page) => page.getByRole('heading', { level: 1 });
const kept = (page: Page) => page.evaluate((key) => sessionStorage.getItem(key), KEY);

/** What the tab keeps after another request came in it, while this page is still about its own. */
const keepInstead = (page: Page, request: string) =>
  page.evaluate(({ key, value }) => sessionStorage.setItem(key, value), {
    key: KEY,
    value: request,
  });

const arrive = (page: Page, request: string) => page.goto(`/connect#request=${request}`);

async function open(page: Page, user: string, asked: Parameters<typeof storeRequest>[1] = HOSTED) {
  await signIn(page, user);
  const request = await storeRequest(page, asked);
  await arrive(page, request);
  await expect(button(page, 'connect.refuse')).toBeEnabled();
  return request;
}

async function approve(page: Page) {
  await button(page, 'connect.approve').tap();
  await button(page, 'connect.confirm').tap();
}

/** Answers the decision, and lists what was sent. */
async function answerDecision(page: Page, answer: (route: Route) => unknown) {
  const sent: unknown[] = [];
  await page.route(DECISION, async (route) => {
    sent.push(route.request().postDataJSON());
    await answer(route);
  });
  return sent;
}

async function expectGone(page: Page) {
  await expect(heading(page)).toHaveText(t('connect.goneHeading'));
  await expect(page.getByText(t('connect.gone'))).toBeVisible();
  await expect(page.getByRole('button')).toHaveCount(0);
  expect(await kept(page)).toBeNull();
}

async function addressesInHistory(page: Page): Promise<string[]> {
  const devtools = await page.context().newCDPSession(page);
  const { entries } = await devtools.send('Page.getNavigationHistory');
  return entries.map(({ url }) => url);
}

for (const asked of [HOSTED, LOOPBACK]) {
  const isLoopback = asked === LOOPBACK;
  test(`${asked.client_name}: everything is said before the buttons, and approving goes back with a code`, async ({
    page,
  }) => {
    const opened = await answerFor(page, asked);
    const request = await open(page, `approves ${asked.client_name}`.replaceAll(' ', '-'), asked);
    const above = await button(page, 'connect.refuse').boundingBox();
    for (const said of [
      asked.client_name,
      'assistant.test',
      isLoopback ? '127.0.0.1' : 'callback.test',
      asked.redirect_uri,
      t('connect.nameChosen'),
      ...(isLoopback ? [t('connect.loopback')] : []),
      t('assistantScope.read'),
      t('assistantScope.propose'),
      t('connect.whose'),
      t('connect.provider'),
      t('connect.noWrites'),
      t('connect.lasts', { days: '30' }),
    ]) {
      const line = page.getByText(said, { exact: true });
      await expect(line).toBeVisible();
      expect((await line.boundingBox())?.y).toBeLessThan(above?.y ?? 0);
    }
    await expect(page.getByText(t('connect.loopback'))).toHaveCount(isLoopback ? 1 : 0);
    await expect(page.getByRole('link')).toHaveCount(0);

    const answered = page.waitForResponse((response) => response.url().endsWith(DECISION));
    const sent: unknown[] = [];
    page.on('request', (one) => {
      if (one.url().endsWith(DECISION)) sent.push(one.postDataJSON());
    });
    let named = '';
    await page.route(DECISION, async (route) => {
      const response = await route.fetch();
      named = (await response.json()).redirect_to;
      await route.fulfill({ response });
    });
    await approve(page);
    await answered;
    await expect(page.getByText('Back at the assistant')).toBeVisible();
    expect(sent).toEqual([{ request, approve: true }]);
    expect(opened).toEqual([named]);
    expect(page.url()).toBe(named);
    const { searchParams } = new URL(named);
    expect(named.startsWith(asked.redirect_uri)).toBe(true);
    expect(searchParams.get('state')).toBe(asked.state);

    // The page gave its place in the history to the assistant's.
    expect((await addressesInHistory(page)).filter((url) => url.includes('/connect'))).toEqual([]);

    await page.goto('/settings/assistants');
    await expect(page.getByText(t('assistants.none'))).toBeVisible();
    await expect(page.getByText(t('assistants.late'))).toBeVisible();
    await exchangeCode(page, searchParams.get('code') ?? '', asked);
    await page.reload();
    await expect(
      page.getByRole('article', { name: `${asked.client_name}, from assistant.test` }),
    ).toBeVisible();
    expect(await kept(page)).toBeNull();
  });
}

test('refusing takes one press and goes back without a code', async ({ page }) => {
  const opened = await answerFor(page, HOSTED);
  const request = await open(page, 'refuses');
  const sent = await answerDecision(page, (route) => route.continue());
  await button(page, 'connect.refuse').dblclick();
  await expect(page.getByText('Back at the assistant')).toBeVisible();
  expect(sent).toEqual([{ request, approve: false }]);
  expect(opened).toHaveLength(1);
  const { searchParams } = new URL(opened[0] ?? '');
  expect(searchParams.get('error')).toBe('access_denied');
  expect(searchParams.has('code')).toBe(false);
  await page.goto('/connect');
  await expectGone(page);
  expect(await readAssistants(page)).toEqual([]);
});

test('a read that no longer finds the request does not hide a decision that is on its way', async ({
  page,
}) => {
  const opened = await answerFor(page, HOSTED);
  await open(page, 'is-read-while-deciding');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const { promise: isDecided, resolve: decided } = Promise.withResolvers<void>();
  const sent = await answerDecision(page, async (route) => {
    const response = await route.fetch();
    decided();
    await held;
    await route.fulfill({ response });
  });
  await approve(page);
  await expect(page.getByText(t('connect.sending'))).toBeVisible();
  // The request is there until the API has decided, which can be after the page says that it sends.
  await isDecided;
  const read = page.waitForResponse((response) => response.url().endsWith(LOOKUP));
  // What the browser says when somebody comes back to the tab, which reads everything again.
  await page.evaluate(() => void window.dispatchEvent(new Event('visibilitychange')));
  expect((await read).status()).toBe(404);
  await page.waitForTimeout(300);
  await expect(page.getByText(t('connect.sending'))).toBeVisible();
  for (const key of ['connect.refuse', 'connect.keep', 'connect.confirm'] as const)
    await expect(button(page, key)).toBeDisabled();
  release();
  await expect(page.getByText('Back at the assistant')).toBeVisible();
  expect(opened).toHaveLength(1);
  expect(sent).toHaveLength(1);
});

for (const [says, key, press] of [
  ['approved', 'connect.approved', approve],
  ['refused', 'connect.refused', (page: Page) => button(page, 'connect.refuse').tap()],
] as const) {
  test(`what is ${says} is the request on the screen, whatever the tab keeps by then`, async ({
    page,
  }) => {
    // An answer without a page, so that this one stays and can be read.
    await page.route('https://callback.test/**', (route) => route.fulfill({ status: 204 }));
    const shown = await open(page, `is-shown-one-and-${says}`);
    const other = await storeRequest(page, { ...HOSTED, client_name: 'Another helper' });
    await keepInstead(page, other);
    const sent = await answerDecision(page, (route) => route.continue());
    await press(page);
    await expect(heading(page)).toHaveText(t(`${key}Heading`));
    await expect(page.getByText(t(key, { host: 'callback.test' }))).toBeVisible();
    // It would stop the browser, which is on its way.
    await expect(page.getByRole('link')).toHaveCount(0);
    expect(sent).toEqual([{ request: shown, approve: says === 'approved' }]);
    expect(await kept(page)).toBe(other);
  });
}

test('a request that was replaced in the tab is decided again after a refusal of the API, and signs in as itself', async ({
  page,
}) => {
  const shown = await open(page, 'is-replaced-in-the-tab');
  const other = await storeRequest(page, LOOPBACK);
  await keepInstead(page, other);
  const json = { detail: 'Later.', codes: ['rate_limited'], fields: {} };
  const sent = await answerDecision(page, (route) => route.fulfill({ status: 429, json }));
  await approve(page);
  await expect(page.getByRole('alert')).toBeVisible();
  expect(await kept(page)).toBe(other);
  await button(page, 'connect.confirm').tap();
  const decided = { request: shown, approve: true };
  await expect.poll(() => sent).toEqual([decided, decided]);
  await expect(page.getByRole('alert')).toBeVisible();
  await page.unroute(DECISION);
  await page.evaluate(async () => {
    const headers = { Authorization: `Bearer ${sessionStorage.getItem('ninety.session')}` };
    await fetch('/api/v1/session', { method: 'DELETE', headers });
  });
  await button(page, 'connect.confirm').tap();
  await expect(page.getByText(t('connect.signInFirst'))).toBeVisible();
  await button(page, 'signIn.continue').tap();
  await page.getByRole('link', { name: 'Approve' }).tap();
  await expect(page.getByText(HOSTED.client_name, { exact: true })).toBeVisible();
});

test('only the API can say that a request is gone, and an answer without an address is unknown', async ({
  page,
}) => {
  await signIn(page, 'meets-a-release');
  const request = await storeRequest(page);
  const hostPage = { status: 404, contentType: 'text/html', body: '<h1>No such app</h1>' };
  await page.route(LOOKUP, (route) => route.fulfill(hostPage));
  await arrive(page, request);
  await expect(page.getByRole('alert')).toHaveText(t('error.unexpected'));
  expect(await kept(page)).toBe(request);
  await page.unroute(LOOKUP);
  await button(page, 'record.tryAgain').tap();
  await expect(button(page, 'connect.approve')).toBeEnabled();

  await answerDecision(page, (route) => route.fulfill(hostPage));
  await approve(page);
  await expect(heading(page)).toHaveText(t('connect.lostHeading'));

  await arrive(page, await storeRequest(page));
  await page.unroute(DECISION);
  await answerDecision(page, (route) => route.fulfill({ json: {} }));
  await approve(page);
  await expect(heading(page)).toHaveText(t('connect.lostHeading'));
});

test('marks piled on a letter do not cover the lines above and below', async ({ page }) => {
  let client_name = 'Z';
  await signIn(page, 'reads-many-marks');
  await page.route(LOOKUP, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ json: { ...(await response.json()), client_name } });
  });
  await arrive(page, await storeRequest(page));
  const lines = [t('connect.heading'), t('connect.name'), t('connect.nameChosen')].map((line) =>
    page.getByText(line, { exact: true }),
  );
  const draw = async () => {
    await expect(page.getByText(client_name, { exact: true })).toBeVisible();
    return Promise.all(lines.map((line) => line.screenshot()));
  };
  const plain = await draw();
  client_name = `Z${'\u0301'.repeat(29)}`;
  await page.reload();
  const marked = await draw();
  expect(marked.map((picture, line) => picture.equals(plain[line] ?? picture.subarray(1)))).toEqual(
    [true, true, true],
  );
});

test('signed out, the person signs in with Hevy and comes back to the same request', async ({
  page,
}) => {
  const request = await storeRequest(page);
  const seen: string[] = [];
  page.on('console', (message) => seen.push(message.text()));
  page.on('request', (one) => {
    // The browser keeps a fragment to itself; Playwright shows it on the page it belongs to.
    seen.push(one.url().split('#')[0] ?? '', JSON.stringify(one.headers()));
  });
  await arrive(page, request);
  await expect(page.getByText(t('connect.signInFirst'))).toBeVisible();
  await expect(page).toHaveURL('/connect');
  expect(await page.evaluate(() => ({ ...sessionStorage }))).toEqual({ [KEY]: request });

  await button(page, 'signIn.continue').tap();
  await page.getByRole('link', { name: 'Deny' }).tap();
  await expect(page.getByRole('alert')).toHaveText(t('signInReturn.accessDenied'));
  await button(page, 'signIn.continue').tap();
  await page.getByRole('link', { name: 'Approve' }).tap();
  await expect(page.getByText(HOSTED.client_name, { exact: true })).toBeVisible();
  await expect(page).toHaveURL('/connect');
  await page.reload();
  await expect(page.getByText(HOSTED.client_name, { exact: true })).toBeVisible();

  seen.push(...(await addressesInHistory(page)));
  seen.push(
    await page.evaluate(() => {
      const { innerText } = document.body;
      return [JSON.stringify(history.state), document.cookie, innerText].join('\n');
    }),
  );
  seen.push(await page.evaluate(() => JSON.stringify({ ...localStorage })));
  expect(seen.join('\n')).not.toContain(request);

  await answerFor(page, HOSTED);
  await approve(page);
  await expect(page.getByText('Back at the assistant')).toBeVisible();
  await page.goto('/');
  await expect(page.getByText(t('home.connected'))).toBeVisible();
  expect(await kept(page)).toBeNull();
  // The next sign-in in this tab leads home again.
  await page.evaluate(() => sessionStorage.clear());
  await signIn(page, 'comes-back-later');
  await expect(page).toHaveURL('/');
});

test('a request that cannot be shown says one thing, whatever is wrong with it', async ({
  page,
}) => {
  await page.goto('/connect');
  await expectGone(page);
  await signIn(page, 'arrives-too-late');
  await page.goto('/connect');
  await expectGone(page);
  const expired = await storeRequest(page, { ...HOSTED, minutes_ago: 11 });
  for (const request of [expired, 'u'.repeat(43), 'too-short', '%3Cb%3E', '']) {
    await page.goto('about:blank');
    await arrive(page, request);
    await expectGone(page);
    await expect(page).toHaveURL('/connect');
  }
  await page.getByRole('link', { name: t('connect.homeLink') }).tap();
  await expect(page.getByText(t('home.connected'))).toBeVisible();
});

test('a second request in the same tab takes the place of the first, and leaves no trace either', async ({
  page,
}) => {
  await open(page, 'is-asked-twice');
  const second = await storeRequest(page, LOOPBACK);
  // The page is open, so the browser loads nothing by itself.
  await page.evaluate((request) => void (location.hash = `request=${request}`), second);
  await expect(page.getByText(LOOPBACK.client_name, { exact: true })).toBeVisible();
  await expect(page).toHaveURL('/connect');
  expect((await addressesInHistory(page)).join('\n')).not.toContain(second);
  expect(await page.evaluate(() => JSON.stringify(history.state))).not.toContain(second);

  // An address without a handle is not about the request before it either.
  await page.evaluate(() => void (location.hash = 'request='));
  await expectGone(page);
});

test('a request that was decided elsewhere, or runs out while it is read, is gone', async ({
  page,
}) => {
  await answerFor(page, HOSTED);
  const request = await open(page, 'decides-in-two-tabs');
  const decideElsewhere = async (handle: string) => {
    const headers = await page.evaluate(() => ({
      Authorization: `Bearer ${sessionStorage.getItem('ninety.session')}`,
    }));
    const data = { request: handle, approve: false };
    expect((await page.request.post(DECISION, { headers, data })).status()).toBe(200);
  };
  await decideElsewhere(request);
  await approve(page);
  await expectGone(page);

  await page.clock.install();
  await page.goto('about:blank');
  const another = await storeRequest(page);
  await arrive(page, another);
  await button(page, 'connect.approve').tap();
  await decideElsewhere(another);
  await page.clock.fastForward(61_000);
  await expectGone(page);
});

test('an address that the request did not name is not followed', async ({ page }) => {
  const elsewhere: string[] = [];
  await page.route('https://callback.test.elsewhere.test/**', (route) => {
    elsewhere.push(route.request().url());
    return route.fulfill({ body: 'Elsewhere' });
  });
  await open(page, 'is-sent-elsewhere');
  const sent = await answerDecision(page, (route) =>
    route.fulfill({ json: { redirect_to: 'https://callback.test.elsewhere.test/done?code=1' } }),
  );
  await approve(page);
  await expect(heading(page)).toHaveText(t('connect.elsewhereHeading'));
  await expect(page.getByText(t('connect.elsewhere'))).toBeVisible();
  await expect(page.locator(':focus')).toHaveText(t('connect.elsewhereHeading'));
  await expect(page).toHaveURL('/connect');
  expect(elsewhere).toEqual([]);
  expect(sent).toHaveLength(1);
});

test('a decision whose answer is lost is not sent again, and the list is where to look', async ({
  page,
}) => {
  const request = await open(page, 'loses-the-decision');
  const sent = await answerDecision(page, async (route) => {
    await route.fetch();
    await route.abort();
  });
  await approve(page);
  await expect(heading(page)).toHaveText(t('connect.lostHeading'));
  await expect(page.getByText(t('connect.lost'))).toBeVisible();
  await expect(page.getByRole('button')).toHaveCount(0);
  expect(await kept(page)).toBeNull();
  await page.getByRole('link', { name: t('connect.listLink') }).tap();
  await expect(heading(page)).toHaveText(t('assistants.heading'));
  // Its code was never carried to the assistant.
  await expect(page.getByText(t('assistants.none'))).toBeVisible();
  await page.goBack();
  await expect(heading(page)).toHaveText(t('connect.lostHeading'));
  // What became of one request is not said about the next.
  await page.getByRole('link', { name: t('connect.listLink') }).tap();
  await expect(page).toHaveURL('/settings/assistants');
  await expect(heading(page)).toHaveText(t('assistants.heading'));
  await keepInstead(page, await storeRequest(page, LOOPBACK));
  await page.goBack();
  await expect(page.getByText(LOOPBACK.client_name, { exact: true })).toBeVisible();
  await page.evaluate(() => sessionStorage.removeItem('ninety.connect'));
  await page.reload();
  await expectGone(page);
  expect(sent).toEqual([{ request, approve: true }]);
});

test('a refusal of the API decides nothing, and the person can decide again', async ({ page }) => {
  await answerFor(page, HOSTED);
  const request = await open(page, 'decides-too-often');
  const detail = 'Too many requests. Try again in a minute.';
  const sent = await answerDecision(page, (route) =>
    sent.length === 1
      ? route.fulfill({ status: 429, json: { detail, codes: ['rate_limited'], fields: {} } })
      : route.continue(),
  );
  await approve(page);
  await expect(page.getByRole('alert')).toHaveText(t('connect.notDecided', { reason: detail }));
  expect(await kept(page)).toBe(request);
  await button(page, 'connect.confirm').tap();
  await expect(page.getByText('Back at the assistant')).toBeVisible();
  expect(sent).toHaveLength(2);
});

test('a session that ended is signed in again, and the request is still there', async ({
  page,
}) => {
  const request = await open(page, 'is-signed-out-meanwhile');
  await page.evaluate(async () => {
    const headers = { Authorization: `Bearer ${sessionStorage.getItem('ninety.session')}` };
    await fetch('/api/v1/session', { method: 'DELETE', headers });
  });
  await approve(page);
  await expect(page.getByText(t('connect.signInFirst'))).toBeVisible();
  await expect.poll(() => kept(page)).toBe(request);
  await button(page, 'signIn.continue').tap();
  await page.getByRole('link', { name: 'Approve' }).tap();
  await expect(button(page, 'connect.approve')).toBeEnabled();
});

test('what the assistant wrote is text, and what it asks for that nobody can explain is not approved', async ({
  page,
}) => {
  const client_name = '<img src=x onerror="window.ran=1"> $& {host}';
  const redirect_uri = `https://callback.test/${'long-'.repeat(95)}`;
  await signIn(page, 'reads-markup');
  await page.route(LOOKUP, async (route) => {
    const response = await route.fetch();
    const real: Request = await response.json();
    const scopes = [...real.scopes, 'ninety:write'];
    await route.fulfill({ json: { ...real, scopes } });
  });
  await arrive(page, await storeRequest(page, { ...HOSTED, client_name, redirect_uri }));
  await expect(page.getByText(client_name, { exact: true })).toBeVisible();
  await expect(page.getByText(redirect_uri, { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  expect(await page.evaluate(() => 'ran' in window)).toBe(false);
  await expect(page.locator('main img, [role="main"] img')).toHaveCount(0);

  await expect(page.getByText('ninety:write', { exact: true })).toBeVisible();
  await expect(page.getByText(t('connect.unknownScope'))).toBeVisible();
  await expect(button(page, 'connect.approve')).toHaveCount(0);
  await expect(button(page, 'connect.refuse')).toBeEnabled();
});

test('no gesture on the first step approves, and the acting button sends once', async ({
  page,
}) => {
  test.setTimeout(60_000);
  await answerFor(page, HOSTED);
  await open(page, 'approves-by-gesture');
  const sent = await answerDecision(page, (route) => route.continue());
  await expectApart(
    page,
    button(page, 'connect.approve'),
    button(page, 'connect.keep'),
    button(page, 'connect.confirm'),
  );
  for (const [gesture, press] of GESTURES) {
    await test.step(gesture, async () => {
      await page.reload();
      await button(page, 'connect.approve').scrollIntoViewIfNeeded();
      await press(page, button(page, 'connect.approve'));
      await page.waitForTimeout(500);
      expect(sent).toEqual([]);
    });
  }
  await page.reload();
  await button(page, 'connect.refuse').scrollIntoViewIfNeeded();
  const refuse = await button(page, 'connect.refuse').boundingBox();
  await page.touchscreen.tap(5, 5);
  await page.touchscreen.tap((refuse?.x ?? 0) + 40, (refuse?.y ?? 0) + 20);
  await expect(page.getByText(t('connect.ignored'))).toBeVisible();
  expect(sent).toEqual([]);
  await button(page, 'connect.approve').focus();
  for (let repeated = 0; repeated < 5; repeated += 1) await page.keyboard.down('Enter');
  await page.keyboard.up('Enter');
  await expect(page.getByRole('group', { name: t('connect.step') })).toBeFocused();
  await expect(button(page, 'connect.confirm')).toBeEnabled();
  await button(page, 'connect.confirm').dispatchEvent('click', { detail: 1 });
  expect(sent).toEqual([]);
  // Three clicks in one go, before anything can be drawn.
  await button(page, 'connect.confirm').evaluate((element: HTMLElement) => {
    for (let press = 0; press < 3; press += 1) element.click();
  });
  await expect(page.getByText('Back at the assistant')).toBeVisible();
  expect(sent).toHaveLength(1);
});

test('nothing that decides is drawn before the request is read, and a failed read can be repeated', async ({
  page,
}) => {
  await signIn(page, 'reads-the-request-late');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  const detail = 'Too many requests. Try again in a minute.';
  await page.route(LOOKUP, async (route) => {
    await held;
    await route.fulfill({ status: 429, json: { detail, codes: ['rate_limited'], fields: {} } });
  });
  const request = await storeRequest(page);
  await arrive(page, request);
  await expect(page.getByText(t('connect.loading'))).toBeVisible();
  await expect(page.getByRole('button')).toHaveCount(0);
  release();
  await expect(page.getByRole('alert')).toHaveText(detail);
  expect(await kept(page)).toBe(request);
  await page.unroute(LOOKUP);
  await button(page, 'record.tryAgain').tap();
  await expect(button(page, 'connect.approve')).toBeEnabled();
});

test('the consent screen fits 1280 pixels too, with controls that can be hit', async ({
  openScreen,
}) => {
  const page = await openScreen(1280, 844);
  await open(page, 'measures-the-request', LOOPBACK);
  await button(page, 'connect.approve').tap();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(1280);
  for (const control of await page.getByRole('button').all())
    expect((await control.boundingBox())?.height).toBeGreaterThanOrEqual(48);
});
