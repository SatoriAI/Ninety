import { expect, test } from 'vitest';

import { t } from '@/i18n/t';

import { ApiError, errText } from './errors';
import { ensureOk, unwrap } from './unwrap';

const refusal = { detail: 'The proposal is out of date.', codes: ['stale'], fields: {} };

const answer = <T>(status: number, rest: { data?: T; error?: unknown } = {}) =>
  Promise.resolve({ response: new Response(null, { status }), ...rest });

test('unwrap returns the body of a successful answer', async () => {
  await expect(unwrap(answer(200, { data: { status: 'ok' } }))).resolves.toEqual({ status: 'ok' });
});

test('unwrap throws the status and the body of a refusal', async () => {
  await expect(unwrap(answer(409, { error: refusal }))).rejects.toMatchObject({
    name: 'ApiError',
    status: 409,
    body: refusal,
  });
});

test('unwrap refuses a successful answer that has no body', async () => {
  await expect(unwrap(answer(204))).rejects.toMatchObject({ status: 204 });
});

test('ensureOk accepts an answer with no body', async () => {
  await expect(ensureOk(answer(204))).resolves.toBeUndefined();
});

test('ensureOk throws a refusal', async () => {
  await expect(ensureOk(answer(409, { error: refusal }))).rejects.toMatchObject({ status: 409 });
});

test('a refusal is shown in the words of the API', async () => {
  const error: unknown = await ensureOk(answer(409, { error: refusal })).catch((e: unknown) => e);
  expect(errText(error, t)).toBe(refusal.detail);
});

test.each([
  '<html>Bad gateway</html>',
  { detail: [{ msg: 'Field required' }], codes: [], fields: {} },
  { detail: 'upstream refused', codes: 'stale', fields: {} },
  { detail: 'upstream refused', codes: [] },
])('a body in another shape is never shown: %j', (body) => {
  expect(errText(new ApiError(502, body), t)).toBe(t('error.unexpected'));
});

test('a failed connection says that the server cannot be reached', () => {
  expect(errText(new TypeError('Failed to fetch'), t)).toBe(t('error.unreachable'));
});
