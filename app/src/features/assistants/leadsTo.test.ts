import { expect, test } from 'vitest';

import { leadsTo } from './leadsTo';

const URI = 'https://assistant.test/callback';

test.each([
  [`${URI}?code=1`, URI],
  [`${URI}?a=1&code=1`, `${URI}?a=1`],
  ['http://127.0.0.1:4321/callback?code=1', 'http://127.0.0.1:4321/callback'],
])('%s answers %s', (redirectTo, redirectUri) => {
  expect(leadsTo(redirectTo, redirectUri)).toBe(true);
});

test.each([
  'https://elsewhere.test/callback?code=1',
  'https://assistant.test.elsewhere.test/callback?code=1',
  `${URI}/more?code=1`,
  `${URI}#code=1`,
  URI,
  `${URI}&code=1`,
  `javascript:alert(1)//${URI}?code=1`,
  `${URI.toUpperCase()}?code=1`,
])('%s is not followed', (redirectTo) => {
  expect(leadsTo(redirectTo, URI)).toBe(false);
});

test.each([
  ['https://assistant.test&@elsewhere.test/?code=1', 'https://assistant.test'],
  ['http://127.0.0.1:8000&@elsewhere.test/?code=1', 'http://127.0.0.1:8000'],
  [`${URI}?a=1?code=1`, `${URI}?a=1`],
  ['not an address?code=1', 'not an address'],
])('%s does not answer %s', (redirectTo, redirectUri) => {
  expect(leadsTo(redirectTo, redirectUri)).toBe(false);
});
