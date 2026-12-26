import { afterEach, beforeEach, expect, test, vi } from 'vitest';

let stored: Map<string, string>;

beforeEach(() => {
  stored = new Map();
  vi.resetModules();
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => void stored.set(key, value),
    removeItem: (key: string) => void stored.delete(key),
  });
});

afterEach(() => void vi.unstubAllGlobals());

test('a session survives a page load and ends for good', async () => {
  (await import('./session')).startSession('token');
  vi.resetModules();
  const reloaded = await import('./session');
  expect(reloaded.sessionToken()).toBe('token');
  reloaded.endSession();
  expect(reloaded.isSignedIn()).toBe(false);
  expect(stored.size).toBe(0);
});

test('ending a session leaves a newer one of the tab alone', async () => {
  const session = await import('./session');
  session.startSession('older');
  stored.set('ninety.session', 'newer');
  expect(session.isSessionOfTheTab()).toBe(false);
  session.endSession();
  expect(session.isSignedIn()).toBe(false);
  expect(stored.get('ninety.session')).toBe('newer');
});

test('without storage the session lasts as long as the page', async () => {
  vi.stubGlobal('sessionStorage', undefined);
  const session = await import('./session');
  session.startSession('token');
  expect(session.sessionToken()).toBe('token');
});

test('a page that could not store its session compares again once that has ended', async () => {
  const session = await import('./session');
  const write = vi.spyOn(sessionStorage, 'setItem').mockImplementation(() => {});
  session.startSession('token');
  expect(session.isSessionOfTheTab()).toBe(true);
  write.mockRestore();
  session.endSession();
  stored.set('ninety.session', 'newer');
  expect(session.isSessionOfTheTab()).toBe(false);
});

test('a listener hears of a session that starts or ends until it stops listening', async () => {
  const session = await import('./session');
  const listener = vi.fn<() => void>();
  const stop = session.onSessionChange(listener);
  session.startSession('token');
  session.endSession();
  stop();
  session.startSession('another');
  expect(listener).toHaveBeenCalledTimes(2);
});

test('a deleted account is remembered until somebody signs in, and not after a sign-out', async () => {
  const session = await import('./session');
  session.startSession('token');
  session.endSession();
  expect(session.wasAccountDeleted()).toBe(false);
  session.startSession('token');
  session.endDeletedAccount();
  expect(session.isSignedIn()).toBe(false);
  expect(session.wasAccountDeleted()).toBe(true);
  session.startSession('another');
  expect(session.wasAccountDeleted()).toBe(false);
});
