import { defineConfig } from 'vitest/config';

export default defineConfig({
  resolve: { tsconfigPaths: true },
  test: {
    include: ['src/**/*.test.ts', 'browser-tests/**/*.test.ts'],
    exclude: ['src/**/*.browser.test.ts'],
  },
});
