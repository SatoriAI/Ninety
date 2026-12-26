import { defineConfig } from '@playwright/test';

import { testPort } from './browser-tests/testPort';

if (process.env.EXPO_PUBLIC_API_URL !== '') {
  throw new Error(
    'EXPO_PUBLIC_API_URL is not empty. The web build under test has to call the address it is ' +
      'served from. Run `make test-app` from the repository root, which sets it for both.',
  );
}

export default defineConfig({
  globalSetup: './browser-tests/globalSetup.ts',
  testDir: 'src',
  testMatch: '**/*.browser.test.ts',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  // CI counts what each shard ran, and compares the sum with what there is.
  reporter: process.env.CI
    ? [['dot'], ['json', { outputFile: 'test-results/browser-tests.json' }]]
    : 'list',
  // The app retries a failed request for seven seconds before it shows the error.
  expect: { timeout: 15_000 },
  use: {
    baseURL: `http://127.0.0.1:${testPort(__dirname, process.env.APP_TEST_PORT)}`,
    browserName: 'chromium',
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
    trace: 'off',
    // Unset, Playwright starts the browser that `playwright install` downloaded.
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH },
  },
});
