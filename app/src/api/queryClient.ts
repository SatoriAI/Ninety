import { QueryClient } from '@tanstack/react-query';

import { ApiError, SupersededError } from './errors';
import { onSessionChange } from './session';

const MAX_RETRIES = 3;

export function createQueryClient(): QueryClient {
  const client = new QueryClient({
    defaultOptions: {
      queries: {
        retry: (failures, error) => failures < MAX_RETRIES && !isRefusal(error),
      },
      // Offline, TanStack would keep a write and send it later. It has to fail and say so.
      mutations: { networkMode: 'always' },
    },
  });
  // What one account was shown or has asked for must never be on the screen of the next.
  onSessionChange(() => client.clear());
  return client;
}

// The same request gets the same refusal, so asking again only delays the message.
function isRefusal(error: Error): boolean {
  return error instanceof SupersededError || (error instanceof ApiError && error.status < 500);
}
