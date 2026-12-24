import { afterEach, beforeEach, expect, test, vi } from 'vitest';

type Answer = () => Response | Promise<Response>;

const issued: Answer = () => Response.json({ token: 'new' }, { status: 201 });

beforeEach(() => {
  const stored = new Map([['ninety.sign-in', 'verifier']]);
  vi.resetModules();
  vi.stubEnv('EXPO_PUBLIC_API_URL', 'http://api.test');
  vi.stubGlobal('ninetyReturnedFragment', '#code=abc');
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => void stored.set(key, value),
    removeItem: (key: string) => void stored.delete(key),
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

/** Finishes a sign-in against an API that answers `create` and `end`, and lists what it was asked. */
async function finish(earlier: string | null, create: Answer, end: Answer) {
  const asked: string[] = [];
  vi.stubGlobal('fetch', async (request: Request) => {
    const { method, headers } = request;
    asked.push(`${method} ${headers.get('Authorization')}`);
    return method === 'POST' ? create() : end();
  });
  const session = await import('@/api/session');
  if (earlier !== null) session.startSession(earlier);
  const { finishSignIn } = await import('./finishSignIn');
  const result = await finishSignIn().then(
    () => 'finished',
    () => 'failed',
  );
  return { result, asked, token: session.sessionToken() };
}

test('a first sign-in has no session to end', async () => {
  const { asked, token } = await finish(null, issued, () => new Response(null, { status: 204 }));
  expect(asked).toEqual(['POST null']);
  expect(token).toBe('new');
});

test.each<[string, Answer]>([
  ['ended', () => new Response(null, { status: 204 })],
  ['already over', () => Response.json({}, { status: 401 })],
  ['not ended by a server error', () => Response.json({}, { status: 500 })],
  ['not ended without a connection', () => Promise.reject(new TypeError('Failed to fetch'))],
])('signing in again replaces a session that is %s', async (_, end) => {
  const { result, asked, token } = await finish('earlier', issued, end);
  expect(asked).toEqual(['POST Bearer earlier', 'DELETE Bearer earlier']);
  expect(result).toBe('finished');
  expect(token).toBe('new');
});

test('an answer without a token fails and leaves the session there was alone', async () => {
  const { result, asked, token } = await finish(
    'earlier',
    () => Response.json({ token: null }, { status: 201 }),
    () => new Response(null, { status: 204 }),
  );
  expect(result).toBe('failed');
  expect(asked).toEqual(['POST Bearer earlier']);
  expect(token).toBe('earlier');
});
