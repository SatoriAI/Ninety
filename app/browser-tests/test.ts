import { test as base, expect, type BrowserContext, type Page } from '@playwright/test';

let addressesOfThisWorker = 0;

/** An address nobody else is counted under. */
function newAddress(workerIndex: number) {
  addressesOfThisWorker += 1;
  // One worker runs more than 255 tests, and what is no address is counted with everybody else's.
  const [high, low] = [addressesOfThisWorker >> 8, addressesOfThisWorker & 255];
  return { 'X-Real-IP': `10.${workerIndex}.${high}.${low}` };
}

const ABOUT_A_HEADER = /Content.Security.Policy|Permissions-Policy/i;

/** Runs in the page: what the browser reports to it, said on the console as well. */
function sayViolations() {
  document.addEventListener('securitypolicyviolation', ({ effectiveDirective, blockedURI }) => {
    console.error(`Content Security Policy event: ${effectiveDirective} ${blockedURI}`);
  });
}

type Fixtures = {
  /**
   * What the browser says about the headers of the pages, in every window of the test. A test fails
   * when any is left at its end.
   */
  complaints: string[];
  /** Another person at a screen of this size, for tests that have to wait at several sizes. */
  openScreen: (width: number, height: number) => Promise<Page>;
};

/** A test that signs in for real, from an address of its own. */
export const test = base.extend<Fixtures>({
  complaints: [
    async ({ browser }, use) => {
      const complaints: string[] = [];
      const listen = (context: BrowserContext) => {
        context.on('console', (message) => {
          if (ABOUT_A_HEADER.test(message.text())) complaints.push(message.text());
        });
        context.addInitScript(sayViolations).catch((error) => complaints.push(String(error)));
      };
      browser.on('context', listen);
      await use(complaints);
      browser.off('context', listen);
      expect(complaints).toEqual([]);
    },
    { auto: true },
  ],
  extraHTTPHeaders: async ({ extraHTTPHeaders }, use, { workerIndex }) => {
    await use({ ...extraHTTPHeaders, ...newAddress(workerIndex) });
  },
  openScreen: async ({ browser, baseURL }, use, { workerIndex }) => {
    const contexts: Awaited<ReturnType<typeof browser.newContext>>[] = [];
    await use(async (width, height) => {
      const context = await browser.newContext({
        baseURL,
        viewport: { width, height },
        hasTouch: true,
        isMobile: true,
        extraHTTPHeaders: newAddress(workerIndex),
      });
      contexts.push(context);
      return context.newPage();
    });
    await Promise.all(contexts.map((context) => context.close()));
  },
});
