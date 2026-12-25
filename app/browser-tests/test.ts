import { test as base, type Page } from '@playwright/test';

let addressesOfThisWorker = 0;

/** An address nobody else is counted under. */
function newAddress(workerIndex: number) {
  addressesOfThisWorker += 1;
  return { 'X-Real-IP': `10.0.${workerIndex}.${addressesOfThisWorker}` };
}

type Fixtures = {
  /** Another person at a screen of this size, for tests that have to wait at several sizes. */
  openScreen: (width: number, height: number) => Promise<Page>;
};

/** A test that signs in for real, from an address of its own. */
export const test = base.extend<Fixtures>({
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
