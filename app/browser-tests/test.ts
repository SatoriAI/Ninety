import { test as base } from '@playwright/test';

let testsOfThisWorker = 0;

/** A test that signs in for real, from an address nobody else is counted under. */
export const test = base.extend({
  extraHTTPHeaders: async ({ extraHTTPHeaders }, use, { workerIndex }) => {
    testsOfThisWorker += 1;
    const address = `10.0.${workerIndex}.${testsOfThisWorker}`;
    await use({ ...extraHTTPHeaders, 'X-Real-IP': address });
  },
});
