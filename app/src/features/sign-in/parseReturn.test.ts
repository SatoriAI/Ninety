import { expect, test } from 'vitest';

import { parseReturn, readSignInError } from './parseReturn';

test('a code is read from the fragment, with its escapes undone', () => {
  expect(parseReturn('#code=a%2Bb_c-d')).toEqual({ code: 'a+b_c-d' });
});

test.each(['access_denied', 'sign_in_expired', 'hevy_unavailable', 'sign_in_failed'] as const)(
  'the reason %s is read from the fragment',
  (error) => {
    expect(parseReturn(`#error=${error}`)).toEqual({ error });
  },
);

test.each(['Call+this+number', 'toString'])('a made-up reason is a plain failure: %s', (slug) => {
  expect(parseReturn(`#error=${slug}`)).toEqual({ error: 'sign_in_failed' });
});

test('an address with a reason and a code did not sign anybody in', () => {
  expect(parseReturn('#code=abc&error=access_denied')).toEqual({ error: 'access_denied' });
});

test.each(['', '#', '#code=', '#state=abc'])('there is nothing to finish in "%s"', (fragment) => {
  expect(parseReturn(fragment)).toBeNull();
});

test('a route parameter is a reason only when it is a known one', () => {
  expect(readSignInError('access_denied')).toBe('access_denied');
  for (const param of ['Call this number', 'toString', '', ['access_denied'], undefined]) {
    expect(readSignInError(param)).toBeNull();
  }
});
