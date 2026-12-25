import { expect } from '@playwright/test';

import { t } from '@/i18n/t';

import { test } from '../../../browser-tests/test';

test('what is injected into a page does not run, and the app does', async ({
  page,
  complaints,
}) => {
  await page.route('/sign-in', async (route) => {
    const response = await route.fetch();
    const injected =
      '<script>window.ran = "script"</script>' +
      '<img src="/gone.png" onerror="window.ran = \'handler\'">' +
      '<script src="https://elsewhere.test/script.js"></script>';
    const body = (await response.text()).replace('<div id="root">', `${injected}$&`);
    expect(body).toContain(injected);
    await route.fulfill({ response, body });
  });
  await page.route('https://elsewhere.test/**', (route) =>
    route.fulfill({ contentType: 'text/javascript', body: 'window.ran = "elsewhere"' }),
  );
  await page.goto('/sign-in');
  await expect(page.getByRole('button', { name: t('signIn.continue') })).toBeVisible();

  // Dispatched by hand, because the policy does not load the image whose error would call it.
  await page.locator('img').first().dispatchEvent('error');
  await page.evaluate(() => {
    const script = document.createElement('script');
    script.textContent = 'window.ran = "added"';
    document.body.append(script);
  });
  expect(await page.evaluate(() => 'ran' in window)).toBe(false);

  for (const said of [
    'event: script-src-elem inline',
    'event: script-src-attr inline',
    'event: script-src-elem https://elsewhere.test/script.js',
  ]) {
    await expect.poll(() => complaints.join('\n')).toContain(said);
  }
  complaints.splice(0);
});

test('a page does not talk to another origin or show itself in a frame', async ({
  page,
  complaints,
}) => {
  await page.goto('/sign-in');
  const answered = await page.evaluate(() =>
    fetch('https://elsewhere.test/', { mode: 'no-cors' }).then(
      () => true,
      () => false,
    ),
  );
  expect(answered).toBe(false);
  const said = () => complaints.join('\n');
  await expect.poll(said).toContain('event: connect-src https://elsewhere.test');

  // A page without a policy of its own, so that only the framed one can object.
  await page.route('**/framing', (route) =>
    route.fulfill({ contentType: 'text/html', body: '<iframe src="/sign-in"></iframe>' }),
  );
  await page.goto('/framing');
  await expect.poll(said).toContain("frame-ancestors 'none'");
  await expect(page.frameLocator('iframe').getByRole('button')).toHaveCount(0);
  complaints.splice(0);
});
