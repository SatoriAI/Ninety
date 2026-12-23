import { afterEach, beforeEach, expect, test, vi } from 'vitest';

const PAGE = 'https://ninety.test/changes/12';

// Node refuses a relative address. A browser resolves it against the page.
class BrowserRequest extends Request {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    super(input instanceof Request ? input : new URL(input, PAGE), init);
  }
}

beforeEach(() => {
  vi.resetModules();
  vi.stubGlobal('Request', BrowserRequest);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

test.each([
  ['an empty address', '', 'https://ninety.test/health'],
  ['no address', undefined, 'https://ninety.test/health'],
  ['the address of another origin', 'http://api.test', 'http://api.test/health'],
])('with %s the app calls the right origin', async (_, address, expected) => {
  const fetch = vi.fn<typeof globalThis.fetch>(async () => Response.json({ status: 'ok' }));
  vi.stubGlobal('fetch', fetch);
  vi.stubEnv('EXPO_PUBLIC_API_URL', address);
  const { api } = await import('./client');
  await api.GET('/health');
  expect(fetch.mock.calls[0]?.[0]).toMatchObject({ url: expected });
});
