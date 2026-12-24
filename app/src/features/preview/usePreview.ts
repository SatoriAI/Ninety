import { useMutation } from '@tanstack/react-query';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';

import type { PreviewRequest } from './draft';

/** Stores nothing. It is a mutation because it runs when somebody asks, and is never retried. */
export function usePreview() {
  return useMutation({
    mutationFn: (typed: PreviewRequest) => {
      // The API reads the digits of the reps itself. A number type would change a long one, and the
      // refusal would then quote something nobody typed.
      const body = typed as unknown as components['schemas']['PreviewRequest'];
      return unwrap(api.POST('/api/v1/preview', { body }));
    },
  });
}
