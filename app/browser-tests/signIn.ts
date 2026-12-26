import { expect, test, type Page } from '@playwright/test';

import { t } from '@/i18n/t';

export const token = (page: Page) => page.evaluate(() => sessionStorage.getItem('ninety.session'));

/**
 * A session of its own for each page; `user` is whom the stand-in for Hevy says it is. A test that is
 * repeated is somebody else each time, or one run would delete the account of the other.
 */
export async function signIn(page: Page, user: string) {
  await page.bringToFront();
  await page.goto('/sign-in');
  await page.getByRole('button', { name: t('signIn.continue') }).tap();
  const approve = page.getByRole('link', { name: 'Approve' });
  const address = await approve.getAttribute('href');
  await page.goto(`${address}&user=${user}-${test.info().repeatEachIndex}`);
  await expect(page.getByText(t('home.connected'))).toBeVisible();
}
