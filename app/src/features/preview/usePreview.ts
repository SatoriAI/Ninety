import { useMutation } from '@tanstack/react-query';

import { api } from '@/api/client';
import { unwrap } from '@/api/unwrap';

import type { PreviewRequest } from './draft';

/** Stores nothing. It is a mutation because it runs when somebody asks, and is never retried. */
export function usePreview() {
  return useMutation({
    mutationFn: (body: PreviewRequest) => unwrap(api.POST('/api/v1/preview', { body })),
  });
}
