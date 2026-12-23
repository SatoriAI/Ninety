import { expect, test } from 'vitest';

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
