import { expect } from '@playwright/test';

import { t } from '@/i18n/t';
import { test } from '../../../browser-tests/test';

test('an unknown address says so and leads home', async ({ page }) => {
  await page.goto('/no/such/page');
  await expect(page.getByRole('heading', { name: t('notFound.heading') })).toBeVisible();
  await page.getByRole('link', { name: t('notFound.homeLink') }).tap();
  await expect(page.getByRole('heading', { name: t('signIn.heading') })).toBeVisible();
  await expect(page).toHaveURL('/sign-in');
});

test('the list of routes is not served', async ({ page }) => {
  await page.goto('/_sitemap');
  await expect(page.getByRole('heading', { name: t('notFound.heading') })).toBeVisible();
});
