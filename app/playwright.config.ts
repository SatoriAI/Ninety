import { defineConfig } from '@playwright/test';

const PORT = 8812;

if (!process.env.EXPO_PUBLIC_API_URL) {
  throw new Error(
    'EXPO_PUBLIC_API_URL is not set. The browser tests answer for the address the web build was ' +
      'made with. Run `make test-app` from the repository root, which sets it for both.',
  );
}

export default defineConfig({
  testDir: 'src',
  testMatch: '**/*.browser.test.ts',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  // The app retries a failed request for seven seconds before it shows the error.
  expect: { timeout: 15_000 },
  use: {
    baseURL: `http://localhost:${PORT}`,
    browserName: 'chromium',
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
    trace: 'off',
    // Unset, Playwright starts the browser that `playwright install` downloaded.
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH },
  },
  // Answers an unknown path with index.html, as the host of the web build has to.
  webServer: {
    // A stopped preview can leave its lock behind, and the next run would refuse to start.
    // `--strictPort` still refuses a second server.
    command: `vite preview --outDir dist --port ${PORT} --strictPort --bypass-lock`,
    port: PORT,
  },
});
