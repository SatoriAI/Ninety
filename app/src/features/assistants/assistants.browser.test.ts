import { expect, type Page } from '@playwright/test';

import { LOCALE, t, type MessageKey } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';

import {
  connectDirectly,
  HOSTED,
  LOOPBACK,
  readAssistants,
} from '../../../browser-tests/assistants';
import { expectApart, GESTURES } from '../../../browser-tests/gestures';
import { signIn } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

const ONE = /\/api\/v1\/assistants\/\d+$/;

const card = (page: Page, name: string) =>
  page.getByRole('article', { name: `${name}, from assistant.test`, exact: true });
const button = (page: Page, name: string, key: MessageKey) =>
  card(page, name).getByRole('button', { name: t(key), exact: true });

/** An account with these assistants, the last one connected first in the list. */
async function open(page: Page, user: string, names: string[]) {
  await signIn(page, user);
  for (const client_name of names) await connectDirectly(page, { ...HOSTED, client_name });
  await page.getByRole('link', { name: t('home.settingsLink') }).tap();
  await page.getByRole('link', { name: t('settings.assistantsLink') }).tap();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(t('assistants.heading'));
  if (names.length > 0) await expect(page.getByRole('article').first()).toBeVisible();
}

function countEnded(page: Page): string[] {
  const sent: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'DELETE') sent.push(request.url());
  });
  return sent;
}

async function end(page: Page, name: string) {
  await button(page, name, 'assistants.end').tap();
  await button(page, name, 'assistants.confirm').tap();
}

test('the list says what each assistant may do and until when, and ends one of them', async ({
  page,
}) => {
  await open(page, 'has-two-assistants', ['First', '<b>Second</b>']);
  await connectDirectly(page, { ...LOOPBACK, scopes: ['ninety:read'] });
  await page.reload();
  const [reader, second] = await readAssistants(page);
  if (!reader || !second) throw new Error('The API lists no assistants.');
  await expect(card(page, second.client_name)).toContainText(t('assistantScope.propose'));
  const shown = card(page, reader.client_name);
  for (const said of [
    'assistant.test',
    t('assistantScope.read'),
    t('assistants.since', { when: formatMoment(reader.created_at, LOCALE) }),
    t('assistants.until', { when: formatMoment(reader.expires_at, LOCALE) }),
  ]) {
    await expect(shown.getByText(said, { exact: true })).toBeVisible();
  }
  await expect(shown.getByText(t('assistantScope.propose'))).toHaveCount(0);

  await expect(page.getByText(t('assistants.ending'))).toBeVisible();
  const sent = countEnded(page);
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route(ONE, async (route) => {
    await held;
    await route.continue();
  });
  // Connected after the list was read, so only another read can show it.
  await connectDirectly(page, { ...HOSTED, client_name: 'Third' });
  await end(page, second.client_name);
  await expect(card(page, second.client_name)).toContainText(t('assistants.sending'));
  for (const key of ['assistants.keep', 'assistants.confirm'] as const)
    await expect(button(page, second.client_name, key)).toBeDisabled();
  await expect(button(page, 'First', 'assistants.end')).toBeDisabled();
  release();
  await expect(page.locator(':focus')).toHaveText(
    t('assistants.ended', { host: 'assistant.test' }),
  );
  await expect(card(page, second.client_name)).toHaveCount(0);
  await expect(card(page, 'Third')).toBeVisible();
  await expect(page.getByRole('article')).toHaveCount(3);
  expect((await readAssistants(page)).map(({ client_name }) => client_name)).toEqual([
    'Third',
    reader.client_name,
    'First',
  ]);
  expect(sent).toHaveLength(1);
});

test('older assistants are read page by page, and an empty list says so', async ({ page }) => {
  const names = Array.from({ length: 21 }, (_, number) => `Helper ${number + 1}`);
  await open(page, 'has-many-assistants', names);
  await expect(page.getByRole('article')).toHaveCount(20);
  await page.getByRole('button', { name: t('assistants.more') }).tap();
  await expect(page.getByRole('article')).toHaveCount(21);
  await end(page, 'Helper 1');
  await expect(page.getByRole('article')).toHaveCount(20);
  await expect(page.getByRole('button', { name: t('assistants.more') })).toHaveCount(0);

  await page.evaluate(() => sessionStorage.clear());
  await open(page, 'has-no-assistant', []);
  await expect(page.getByText(t('assistants.none'))).toBeVisible();
});

test('an access that was ended before counts as ended, also when the list cannot be read', async ({
  page,
}) => {
  await open(page, 'ends-it-twice', ['First', 'Second']);
  const [second] = await readAssistants(page);
  const headers = await page.evaluate(() => ({
    Authorization: `Bearer ${sessionStorage.getItem('ninety.session')}`,
  }));
  const path = `/api/v1/assistants/${second?.id}`;
  expect((await page.request.delete(path, { headers })).status()).toBe(204);
  const json = { detail: 'Later.', codes: ['rate_limited'], fields: {} };
  await page.route('/api/v1/assistants?**', (route) => route.fulfill({ status: 429, json }));
  await page.route('/api/v1/assistants', (route) => route.fulfill({ status: 429, json }));
  await end(page, 'Second');
  await expect(card(page, 'Second')).toHaveCount(0);
  await expect(card(page, 'First')).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(page.getByText(t('assistants.ended', { host: 'assistant.test' }))).toBeVisible();
});

test('a lost answer and a refusal are said at the row, and ending it again is possible', async ({
  page,
}) => {
  await open(page, 'loses-the-ending', ['First', 'Second']);
  await page.route(ONE, (route) => route.abort());
  await end(page, 'First');
  const alert = card(page, 'First').getByRole('alert');
  await expect(alert).toHaveText(t('assistants.lost'));
  await page.route(ONE, (route) =>
    route.fulfill({ status: 429, json: { detail: 'Later.', codes: ['rate_limited'], fields: {} } }),
  );
  await button(page, 'First', 'assistants.confirm').tap();
  await expect(alert).toHaveText(t('assistants.notEnded', { reason: 'Later.' }));
  await expect(page.getByRole('alert')).toHaveCount(1);
  await page.route(ONE, (route) =>
    route.fulfill({ status: 404, contentType: 'text/html', body: '<h1>No such app</h1>' }),
  );
  await button(page, 'First', 'assistants.confirm').tap();
  await expect(alert).toHaveText(t('assistants.lost'));
  await page.unroute(ONE);
  await button(page, 'First', 'assistants.confirm').tap();
  await expect(card(page, 'First')).toHaveCount(0);
});

test('no gesture on the first step ends an access, and a double press on the second ends one', async ({
  page,
}) => {
  test.setTimeout(60_000);
  await open(page, 'ends-by-gesture', ['First', 'Second']);
  const sent = countEnded(page);
  await expectApart(
    page,
    button(page, 'Second', 'assistants.end'),
    button(page, 'Second', 'assistants.keep'),
    button(page, 'Second', 'assistants.confirm'),
  );
  for (const [gesture, press] of GESTURES) {
    await test.step(gesture, async () => {
      await page.reload();
      await press(page, button(page, 'Second', 'assistants.end'));
      await page.waitForTimeout(500);
      expect(sent).toEqual([]);
    });
  }
  await page.reload();
  await button(page, 'Second', 'assistants.end').tap();
  const confirm = button(page, 'Second', 'assistants.confirm');
  await expect(confirm).toBeEnabled();
  await confirm.dblclick();
  await expect(card(page, 'Second')).toHaveCount(0);
  await expect(card(page, 'First')).toBeVisible();
  expect(sent).toHaveLength(1);
});

for (const width of [390, 1280]) {
  test(`the list fits ${width} pixels, with controls that can be hit`, async ({ openScreen }) => {
    const page = await openScreen(width, 844);
    await open(page, `measures-the-list-${width}`, ['W'.repeat(60)]);
    await button(page, 'W'.repeat(60), 'assistants.end').tap();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    for (const control of await page.getByRole('button').all())
      expect((await control.boundingBox())?.height).toBeGreaterThanOrEqual(48);
  });
}
