import { useMutation } from '@tanstack/react-query';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';

type ProgramRequest = components['schemas']['ProgramRequest'];

/** Prepares a program. Nothing reaches Hevy before the proposal is accepted. */
export function useProposeProgram() {
  return useMutation({
    mutationFn: ({ program, preferences, training_maxes }: ProgramRequest) => {
      const body = { program, preferences, training_maxes };
      return unwrap(api.POST('/api/v1/program', { body }));
    },
  });
}
