import type { Browser, BrowserType, LaunchOptions, Page } from '@playwright/test';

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
    await use(await context.newPage());
    await browser.close();
  },
});
