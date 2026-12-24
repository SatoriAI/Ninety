import { expect, test } from 'vitest';

import { parseReturn } from './parseReturn';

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
