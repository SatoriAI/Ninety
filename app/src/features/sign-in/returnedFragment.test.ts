import { afterEach, expect, test, vi } from 'vitest';

import { takeReturnedFragment } from './returnedFragment';

afterEach(() => void vi.unstubAllGlobals());

async function openAt(pathname: string, hash: string) {
  const replaceState = vi.fn<History['replaceState']>();
  vi.resetModules();
  vi.stubGlobal('location', { pathname, hash });
  vi.stubGlobal('history', { state: null, replaceState });
  await import('./captureFragment');
  return replaceState;
}

test('the fragment leaves the address when the page loads, and is given once', async () => {
  expect(await openAt('/sign-in/return', '#code=abc')).toHaveBeenCalledWith(
    null,
    '',
    '/sign-in/return',
  );
  expect(takeReturnedFragment()).toBe('#code=abc');
  expect(takeReturnedFragment()).toBe('');
});

test('the fragment of another page is left alone', async () => {
  expect(await openAt('/privacy', '#code=abc')).not.toHaveBeenCalled();
  expect(takeReturnedFragment()).toBe('');
});
