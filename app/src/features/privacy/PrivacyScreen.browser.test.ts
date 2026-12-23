import { expect, test } from '@playwright/test';

import { t } from '@/i18n/t';

test('the privacy page opens by direct link and says that it is a draft', async ({ page }) => {
  await page.goto('/privacy');
  await expect(page.getByRole('heading', { name: t('privacy.heading'), level: 1 })).toBeVisible();
  await expect(page.getByText(t('privacy.draft'))).toBeVisible();
});
