import {
  expect,
  type Browser,
  type BrowserType,
  type LaunchOptions,
  type Page,
} from '@playwright/test';

import { t, type MessageKey } from '@/i18n/t';

import {
  answerFor,
  exchangeCode,
  HOSTED,
  readAssistants,
  storeRequest,
} from '../../../browser-tests/assistants';
import { signIn, token } from '../../../browser-tests/signIn';
import { test as base } from '../../../browser-tests/test';

/**
 * The headless shell the other tests run in has no such cache. Without a browser of its own given,
 * this takes the whole Chromium of `playwright install`, or the Chrome that is on the machine.
 */
function launchKeeping(chromium: BrowserType, given: LaunchOptions): Promise<Browser> {
  const options = { ...given, ignoreDefaultArgs: ['--disable-back-forward-cache'] };
  if (given.executablePath) return chromium.launch(options);
  return chromium
    .launch({ ...options, channel: 'chromium' })
    .catch(() => chromium.launch({ ...options, channel: 'chrome' }));
}

/** A browser that keeps the pages it leaves, as people's do. Playwright turns that off. */
const test = base.extend<{ keeping: Page }>({
  keeping: async ({ playwright, launchOptions, baseURL, extraHTTPHeaders }, use) => {
    const browser = await launchKeeping(playwright.chromium, launchOptions);
    const viewport = { width: 390, height: 844 };
    const context = await browser.newContext({
      baseURL,
      extraHTTPHeaders,
      viewport,
      hasTouch: true,
      isMobile: true,
    });
    await use(await context.newPage());
    await browser.close();
  },
});

const READS = { ...HOSTED, scopes: ['ninety:read'] };

const button = (page: Page, key: MessageKey) =>
  page.getByRole('button', { name: t(key), exact: true });

/** Opens the page of `first` with its second step waiting, and then that of `second`. */
async function openBoth(page: Page, first: string, second: string) {
  await page.goto(`/connect#request=${first}`);
  await button(page, 'connect.approve').tap();
  await expect(button(page, 'connect.confirm')).toBeEnabled();
  await page.evaluate(() => {
    addEventListener('pageshow', ({ persisted }) => {
      if (persisted) Object.assign(window, { persisted });
    });
  });
  await page.goto('/status');
  await page.goto(`/connect#request=${second}`);
  await expect(page.getByText(t('assistantScope.propose'))).toBeVisible();
}

async function goBackToTheFirst(page: Page) {
  await page.evaluate(() => history.go(-2));
  // Without it, the page would have been loaded anew, and this would show nothing. While the browser
  // is still on its way there is no page to ask.
  const wasKept = () => page.evaluate(() => 'persisted' in window).catch(() => false);
  await expect.poll(wasKept).toBe(true);
}

test('a page that the browser kept is read again, and approves what it shows', async ({
  keeping: page,
}) => {
  const opened = await answerFor(page, HOSTED);
  await signIn(page, 'goes-back-to-the-first');
  const first = await storeRequest(page, READS);
  await openBoth(page, first, await storeRequest(page));
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route('**/api/v1/assistant-requests/lookup', async (route) => {
    await held;
    await route.continue();
  });
  await goBackToTheFirst(page);
  await expect(page.getByText(t('connect.loading'))).toBeVisible();
  await expect(page.getByRole('button')).toHaveCount(0);
  release();
  await expect(button(page, 'connect.approve')).toBeEnabled();
  await expect(button(page, 'connect.confirm')).toHaveCount(0);
  await expect(page.getByText(t('assistantScope.propose'))).toHaveCount(0);

  await button(page, 'connect.approve').tap();
  await button(page, 'connect.confirm').tap();
  await expect(page.getByText('Back at the assistant')).toBeVisible();
  const code = new URL(opened[0] ?? '').searchParams.get('code') ?? '';
  await exchangeCode(page, code, READS);
  await page.goto('/');
  const assistants = await readAssistants(page);
  expect(assistants.map(({ scopes }) => scopes)).toEqual([['ninety:read']]);
});

test('a page that the browser kept says that its request was decided meanwhile', async ({
  keeping: page,
}) => {
  await signIn(page, 'goes-back-too-late');
  const first = await storeRequest(page, READS);
  await openBoth(page, first, await storeRequest(page));
  const headers = { Authorization: `Bearer ${await token(page)}` };
  const data = { request: first, approve: false };
  const path = '/api/v1/assistant-requests/decision';
  expect((await page.request.post(path, { headers, data })).status()).toBe(200);
  await goBackToTheFirst(page);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(t('connect.goneHeading'));
  await expect(page.getByRole('button')).toHaveCount(0);
});
