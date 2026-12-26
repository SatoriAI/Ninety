import { MutationObserver, onlineManager } from '@tanstack/react-query';
import { expect, onTestFinished, test, vi } from 'vitest';

import { ApiError, SupersededError, UnreachableError } from './errors';
import { createQueryClient } from './queryClient';
import { endSession } from './session';

async function attemptsWhenFailingWith(error: Error): Promise<number> {
  const queryFn = vi.fn<() => Promise<never>>(() => Promise.reject(error));
  const query = { queryKey: ['anything'], queryFn, retryDelay: 0 };
  await expect(createQueryClient().fetchQuery(query)).rejects.toBe(error);
  return queryFn.mock.calls.length;
}

test.each([400, 401, 409, 499])('a %i is never retried', async (status) => {
  expect(await attemptsWhenFailingWith(new ApiError(status, null))).toBe(1);
});

test('a request that a page may not send any more is never retried', async () => {
  expect(await attemptsWhenFailingWith(new SupersededError())).toBe(1);
});

test('a server error is retried three times', async () => {
  expect(await attemptsWhenFailingWith(new ApiError(500, null))).toBe(4);
});

test('a failed connection is retried three times', async () => {
  expect(
    await attemptsWhenFailingWith(new UnreachableError(new TypeError('Failed to fetch'))),
  ).toBe(4);
});

test('what one session was shown is forgotten when it ends', () => {
  const client = createQueryClient();
  client.setQueryData(['anything'], 'of this account');
  endSession();
  expect(client.getQueryData(['anything'])).toBeUndefined();
});

test('what one session has asked for is forgotten when it ends', async () => {
  const client = createQueryClient();
  const mutation = { mutationKey: ['anything'], mutationFn: async () => 'of this account' };
  await new MutationObserver(client, mutation).mutate();
  expect(client.getMutationCache().getAll()).toHaveLength(1);
  endSession();
  expect(client.getMutationCache().getAll()).toEqual([]);
});

test('a write without a connection fails instead of being sent later', async () => {
  onlineManager.setOnline(false);
  onTestFinished(() => onlineManager.setOnline(true));
  const mutationFn = vi.fn<() => Promise<void>>(async () => {});
  await new MutationObserver(createQueryClient(), { mutationFn }).mutate();
  expect(mutationFn).toHaveBeenCalled();
});
