import { expect, test, type Page, type Route } from '@playwright/test';

import { t } from '@/i18n/t';

const refusal = { detail: 'The API is being updated.', codes: ['updating'], fields: {} };

// The page and the API are on different origins, so the browser reads only a permitted answer.
const headers = { 'Access-Control-Allow-Origin': '*' };

async function openWithHealth(page: Page, answer: (route: Route) => Promise<void>) {
  await page.route(`${process.env.EXPO_PUBLIC_API_URL}/health`, answer);
  await page.goto('/');
}

test('the status the API returned is shown', async ({ page }) => {
  await openWithHealth(page, (route) => route.fulfill({ headers, json: { status: 'ok' } }));
  await expect(page.getByRole('heading', { name: t('health.heading') })).toBeVisible();
  await expect(page.getByText('ok', { exact: true })).toBeVisible();
});

test('a refusal is shown in the words of the API', async ({ page }) => {
  await openWithHealth(page, (route) => route.fulfill({ headers, status: 409, json: refusal }));
  await expect(page.getByRole('alert')).toHaveText(refusal.detail);
});

test('an HTML page from a proxy is never shown', async ({ page }) => {
  await openWithHealth(page, (route) =>
    route.fulfill({
      headers,
      status: 502,
      contentType: 'text/html',
      body: '<html>Bad gateway</html>',
    }),
  );
  await expect(page.getByRole('alert')).toHaveText(t('error.unexpected'));
});

test('a request that gets no answer says that the server cannot be reached', async ({ page }) => {
  await openWithHealth(page, (route) => route.abort());
  await expect(page.getByRole('alert')).toHaveText(t('error.unreachable'));
});
