import { expect, test, vi } from 'vitest';

import { ApiError, UnreachableError } from './errors';
import { createQueryClient } from './queryClient';

async function attemptsWhenFailingWith(error: Error): Promise<number> {
  const queryFn = vi.fn<() => Promise<never>>(() => Promise.reject(error));
  const query = { queryKey: ['anything'], queryFn, retryDelay: 0 };
  await expect(createQueryClient().fetchQuery(query)).rejects.toBe(error);
  return queryFn.mock.calls.length;
}

test.each([400, 401, 409, 499])('a %i is never retried', async (status) => {
  expect(await attemptsWhenFailingWith(new ApiError(status, null))).toBe(1);
});

test('a server error is retried three times', async () => {
  expect(await attemptsWhenFailingWith(new ApiError(500, null))).toBe(4);
});

test('a failed connection is retried three times', async () => {
  expect(
    await attemptsWhenFailingWith(new UnreachableError(new TypeError('Failed to fetch'))),
  ).toBe(4);
});
