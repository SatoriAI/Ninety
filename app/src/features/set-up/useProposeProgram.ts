import { useMutation, useMutationState, useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { keys } from '@/api/queries';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';
import { forgetDraft } from '@/features/preview/keptDraft';

type Schemas = components['schemas'];

/** The latest request for a program, also one that was sent before this screen was opened. */
export function useLatestProposing() {
  return useMutationState({
    filters: { mutationKey: keys.proposing },
    select: ({ mutationId, state }) => ({
      id: mutationId,
      status: state.status,
      proposal: state.data as Schemas['Proposal'] | undefined,
      error: state.error,
    }),
  }).at(-1);
}

/** Prepares a program. Nothing reaches Hevy before the proposal is accepted. */
export function useProposeProgram() {
  const client = useQueryClient();
  return useMutation({
    mutationKey: keys.proposing,
    mutationFn: ({ program, preferences, training_maxes }: Schemas['ProgramRequest']) => {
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
