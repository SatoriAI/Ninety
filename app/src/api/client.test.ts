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

/** The storage of a tab, which can hold another session than the page. */
function stubTab(broken: Partial<Storage> = {}): Map<string, string> {
  const stored = new Map<string, string>();
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => void stored.set(key, value),
    removeItem: (key: string) => void stored.delete(key),
    ...broken,
  });
  return stored;
}

test('nothing is sent with a session that is not the one of the tab, then or later', async () => {
  const stored = stubTab();
  const { api, session, bearersSent } = await askWith(async () => Response.json({}));
  session.startSession('older');
  await api.GET('/api/v1/session');
  for (const held of ['newer', null, 'older']) {
    if (held) stored.set('ninety.session', held);
    else stored.clear();
    await expect(api.GET('/api/v1/session')).rejects.toMatchObject({ name: 'SupersededError' });
  }
  expect(bearersSent()).toEqual(['Bearer older']);
});

test('a session that nobody took is ended by its name, whatever the tab holds', async () => {
  const stored = stubTab();
  const { session, bearersSent } = await askWith(async () => new Response(null, { status: 204 }));
  session.startSession('older');
  stored.set('ninety.session', 'newer');
  const { deleteUnused } = await import('./deleteSession');
  await deleteUnused('unused');
  expect(bearersSent()).toEqual(['Bearer unused']);
  // The page that asks for it can be gone before it is sent.
  expect(vi.mocked(fetch).mock.calls[0]?.[0]).toMatchObject({ keepalive: true });
});

const refuse = () => {
  throw new Error('The browser blocks it');
};

test.each([
  ['written', { setItem: refuse }],
  ['read', { getItem: refuse }],
])('where the storage of the tab cannot be %s, requests are sent as ever', async (_, broken) => {
  stubTab(broken);
  const { api, session, bearersSent } = await askWith(async () => Response.json({}));
  session.startSession('token');
  await api.GET('/api/v1/session');
  expect(bearersSent()).toEqual(['Bearer token']);
});

test('storage that stops answering does not take the session away', async () => {
  stubTab();
  const { api, session, bearersSent } = await askWith(async () => Response.json({}));
  session.startSession('token');
  stubTab({ getItem: refuse });
  await api.GET('/api/v1/session');
  expect(bearersSent()).toEqual(['Bearer token']);
});
