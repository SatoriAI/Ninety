import { queryOptions } from '@tanstack/react-query';

import { api } from './client';
import { unwrap } from './unwrap';

export const keys = {
  health: ['health'],
  session: ['session'],
} as const;

export function healthQuery() {
  return queryOptions({
    queryKey: keys.health,
    queryFn: ({ signal }) => unwrap(api.GET('/health', { signal })),
  });
}

export function sessionQuery() {
  return queryOptions({
    queryKey: keys.session,
    queryFn: ({ signal }) => unwrap(api.GET('/api/v1/session', { signal })),
  });
}
