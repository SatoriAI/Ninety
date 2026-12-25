import { expect } from '@playwright/test';

import { en } from '@/i18n/en';
import { t } from '@/i18n/t';
import { test } from '../../../browser-tests/test';

test('the privacy page opens by direct link and says that it is a draft', async ({ page }) => {
  await page.goto('/privacy');
  await expect(page.getByRole('heading', { name: t('privacy.heading'), level: 1 })).toBeVisible();
  await expect(page.getByText(t('privacy.draft'))).toBeVisible();
});

test('every sentence written for the privacy page is on it', async ({ page }) => {
  await page.goto('/privacy');
  const sentences = Object.entries(en).filter(([key]) => key.startsWith('privacy.'));
  for (const [, sentence] of sentences) {
    await expect(page.getByText(sentence, { exact: true })).toBeVisible();
  }
});
