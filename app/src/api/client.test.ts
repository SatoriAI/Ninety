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

async function askWith(answer: () => Promise<Response>) {
  const fetch = vi.fn<typeof globalThis.fetch>(answer);
  vi.stubGlobal('fetch', fetch);
  const { api } = await import('./client');
  const session = await import('./session');
  const bearersSent = () =>
    fetch.mock.calls.map(([request]) => new Request(request).headers.get('Authorization'));
  return { api, session, bearersSent };
}

test('the session token is sent as the bearer, and nothing is sent without one', async () => {
  const { api, session, bearersSent } = await askWith(async () => Response.json({}));
  await api.GET('/api/v1/session');
  session.startSession('token');
  await api.GET('/api/v1/session');
  expect(bearersSent()).toEqual([null, 'Bearer token']);
});

test.each([
  [401, false],
  [403, true],
  [500, true],
])('after a %i the app is signed in: %s', async (status, expected) => {
  const { api, session } = await askWith(async () => Response.json({}, { status }));
  session.startSession('token');
  await api.GET('/api/v1/session');
  expect(session.isSignedIn()).toBe(expected);
});

test('a late 401 about an earlier session does not end the new one', async () => {
  const { promise, resolve } = Promise.withResolvers<Response>();
  const { api, session } = await askWith(() => promise);
  session.startSession('earlier');
  const late = api.GET('/api/v1/session');
  await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
  session.startSession('new');
  resolve(Response.json({}, { status: 401 }));
  await late;
  expect(session.sessionToken()).toBe('new');
});
