import { queryOptions } from '@tanstack/react-query';

import { api } from './client';
import { unwrap } from './unwrap';

export const keys = {
  health: ['health'],
} as const;

export function healthQuery() {
  return queryOptions({
    queryKey: keys.health,
    queryFn: ({ signal }) => unwrap(api.GET('/health', { signal })),
  });
}
