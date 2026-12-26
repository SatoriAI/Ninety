import {
  expect,
  type Browser,
  type BrowserType,
  type LaunchOptions,
  type Page,
} from '@playwright/test';

import { test as base } from './test';

/**
 * The headless shell the other tests run in keeps no page. Without a browser of its own given,
 * this takes the whole Chromium of `playwright install`, or the Chrome that is on the machine.
 */
function launchKeeping(chromium: BrowserType, given: LaunchOptions): Promise<Browser> {
  const options = { ...given, ignoreDefaultArgs: ['--disable-back-forward-cache'] };
  if (given.executablePath) return chromium.launch(options);
  return chromium
    .launch({ ...options, channel: 'chromium' })
    .catch(() => chromium.launch({ ...options, channel: 'chrome' }));
}

/**
 * Runs in the page, before the app, which could keep the event from it. It notes in the tab, which
 * outlives the page, that it was woken and what could be seen then.
 */
function noteWaking() {
  window.addEventListener('pageshow', ({ persisted }) => {
    if (!persisted) return;
    sessionStorage.setItem('woken', getComputedStyle(document.documentElement).opacity);
  });
}

/** A browser that keeps the pages it leaves, as people's do. Playwright turns that off. */
export const test = base.extend<{ keeping: Page }>({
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
    const page = await context.newPage();
    await page.addInitScript(noteWaking);
    await use(page);
    await browser.close();
  },
});

export const markPage = (page: Page): Promise<number> =>
  page.evaluate(() => {
    document.documentElement.dataset.was = 'here';
    return history.length;
  });

/** Goes back to the page that was marked, which the browser has to have kept. */
export async function goBackTo(page: Page, marked: number) {
  await page.evaluate((at) => history.go(at - history.length), marked);
  const woken = () => page.evaluate(() => sessionStorage.getItem('woken')).catch(() => null);
  await expect.poll(woken).not.toBeNull();
}

export const isStillThePage = (page: Page) =>
  page.evaluate(() => document.documentElement.dataset.was === 'here').catch(() => false);

/**
 * The tab forgets the session with the next page it opens; on this one the app would notice. The
 * server does not forget, as when the request that ends a session is lost.
 */
export const forgetSession = (page: Page) =>
  page.evaluate(() => {
    for (const key of ['ninety.session', 'ninety.connect'])
      window.addEventListener('pagehide', () => sessionStorage.removeItem(key), { once: true });
  });
