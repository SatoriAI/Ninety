import { useMutation, useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { keys } from '@/api/queries';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';

type ProgramRequest = components['schemas']['ProgramRequest'];

/** Prepares a program. Nothing reaches Hevy before the proposal is accepted. */
export function useProposeProgram() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ program, preferences, training_maxes }: ProgramRequest) => {
      const body = { program, preferences, training_maxes };
      return unwrap(api.POST('/api/v1/program', { body }));
    },
    onSuccess: (proposal) => {
      client.setQueryData(keys.proposal(proposal.id), proposal);
      void client.invalidateQueries({ queryKey: keys.proposalLists });
    },
  });
}
