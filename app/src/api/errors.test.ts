import { expect, test } from 'vitest';

import { t } from '@/i18n/t';

import { ApiError, UnreachableError, errText } from './errors';

test('a refusal is shown in the words of the API', () => {
  const refusal = { detail: 'The proposal is out of date.', codes: ['stale'], fields: {} };
  expect(errText(new ApiError(409, refusal), t)).toBe(refusal.detail);
});

test.each([
  '<html>Bad gateway</html>',
  { detail: [{ msg: 'Field required' }], codes: [], fields: {} },
  { detail: 'upstream refused', codes: 'stale', fields: {} },
  { detail: 'upstream refused', codes: [] },
])('a body in another shape is never shown: %j', (body) => {
  expect(errText(new ApiError(502, body), t)).toBe(t('error.unexpected'));
});

test('a request that got no answer says that the server cannot be reached', () => {
  const error = new UnreachableError(new TypeError('Failed to fetch'));
  expect(errText(error, t)).toBe(t('error.unreachable'));
});

test('an answer that is not JSON is not reported as a lost connection', () => {
  expect(errText(new SyntaxError('Unexpected token <'), t)).toBe(t('error.unexpected'));
});
