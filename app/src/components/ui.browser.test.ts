import { expect } from '@playwright/test';

import { t } from '@/i18n/t';
import { test } from '../../browser-tests/test';

test('a screen longer than the phone scrolls to its end', async ({ page }) => {
  await page.goto('/privacy');
  const lastLink = page.getByRole('link', { name: t('privacy.homeLink') });
  await expect(lastLink).toBeVisible();
  await expect(lastLink).not.toBeInViewport();
  // A wheel, because tap() and scrollIntoView can move a clipped container that a person cannot.
  await page.mouse.move(195, 420);
  await page.mouse.wheel(0, 20_000);
  await expect(lastLink).toBeInViewport();
});
