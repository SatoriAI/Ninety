import { expect } from '@playwright/test';

import { en } from '@/i18n/en';
import { t, type MessageKey } from '@/i18n/t';

import { test } from '../../../browser-tests/test';
import { say } from './say';

test('the privacy page opens by direct link and says that it is a draft', async ({ page }) => {
  await page.goto('/privacy');
  await expect(page.getByRole('heading', { name: t('privacy.heading'), level: 1 })).toBeVisible();
  await expect(page.getByText(t('privacy.draft'))).toBeVisible();
});

test('every sentence written for the privacy page is on it', async ({ page }) => {
  await page.goto('/privacy');
  const keys = (Object.keys(en) as MessageKey[]).filter((key) => key.startsWith('privacy.'));
  for (const key of keys) await expect(page.getByText(say(key), { exact: true })).toBeVisible();
});

for (const width of [390, 1280]) {
  test(`the privacy page fits ${width} pixels`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.goto('/privacy');
    await expect(page.getByText(t('privacy.draft'))).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  });
}
