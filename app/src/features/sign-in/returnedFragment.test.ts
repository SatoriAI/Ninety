import { afterEach, expect, test, vi } from 'vitest';

import { takeReturnedFragment } from './returnedFragment';

afterEach(() => void vi.unstubAllGlobals());

async function openAt(pathname: string, hash: string) {
  const replaceState = vi.fn<History['replaceState']>();
  vi.resetModules();
  vi.stubGlobal('location', { pathname, hash });
  vi.stubGlobal('history', { state: null, replaceState });
  vi.stubGlobal('addEventListener', vi.fn<typeof addEventListener>());
  await import('./captureFragment');
  return replaceState;
}

test.each(['/sign-in/return', '/sign-in/return/', '/connect'])(
  'the fragment leaves the address %s when the page loads, and is given once',
  async (path) => {
    expect(await openAt(path, '#code=abc')).toHaveBeenCalledWith(null, '', path);
    expect(takeReturnedFragment()).toBe('#code=abc');
    expect(takeReturnedFragment()).toBe('');
  },
);

test('the fragment of another page is left alone', async () => {
  expect(await openAt('/privacy', '#code=abc')).not.toHaveBeenCalled();
  expect(takeReturnedFragment()).toBe('');
});
