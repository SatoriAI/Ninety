import { useMutation, useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { keys } from '@/api/queries';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';
import { forgetDraft } from '@/features/preview/keptDraft';

type ProgramRequest = components['schemas']['ProgramRequest'];

/** Prepares a program. Nothing reaches Hevy before the proposal is accepted. */
export function useProposeProgram() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ program, preferences, training_maxes }: ProgramRequest) => {
      const body = { program, preferences, training_maxes };
      return unwrap(api.POST('/api/v1/program', { body }));
    },
    // Here and not at the form, because the person can have left it before the answer.
    onSuccess: () => {
      forgetDraft();
      void client.invalidateQueries({ queryKey: keys.proposals });
    },
  });
}
