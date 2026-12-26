import { expect, type Page } from '@playwright/test';

/**
 * Somebody comes back to the tab, which reads everything again. A read that is on its way already is
 * not started twice, and it can be older than what the test has changed. So for each of `paths` this
 * comes back until a new read of it begins, and waits for the answer.
 */
export async function comeBack(page: Page, ...paths: string[]) {
  for (const path of paths) {
    await expect(async () => {
      const [asked] = await Promise.all([
        page.waitForRequest((request) => new URL(request.url()).pathname === path, {
          timeout: 1_000,
        }),
        page.evaluate(() => void window.dispatchEvent(new Event('visibilitychange'))),
      ]);
      await asked.response();
    }).toPass();
  }
}
