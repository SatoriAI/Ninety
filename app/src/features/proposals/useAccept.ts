import {
  useMutation,
  useMutationState,
  useQueryClient,
  type MutationState,
} from '@tanstack/react-query';

import { api } from '@/api/client';
import { ApiError, hasCode } from '@/api/errors';
import { keys, readProposal } from '@/api/queries';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';

type Schemas = components['schemas'];
type Answer = { proposal: Schemas['Proposal']; at: number };

/** Accepting was sent, and nobody heard what became of it. */
export class LostAnswerError extends Error {
  /** Whether the proposal was read again since, so that the screen shows how it stands. */
  readonly readAgain: boolean;
  /** When the answer was given up. */
  readonly at = Date.now();

  constructor(cause: unknown, readAgain: boolean) {
    super('Nobody knows what became of accepting', { cause });
    this.name = 'LostAnswerError';
    this.readAgain = readAgain;
  }
}

/**
 * Accepts a proposal, or finishes the change it became. The request belongs to the proposal and not
 * to the screen, so leaving drops nothing and coming back finds it.
 */
export function useAccept(id: string) {
  const client = useQueryClient();
  const mutationKey = keys.accepting(id);

  async function readAgain(): Promise<Schemas['Proposal']> {
    const proposal = await readProposal(id);
    client.setQueryData(keys.proposal(id), proposal);
    return proposal;
  }

  async function send(): Promise<Schemas['Proposal']> {
    const params = { path: { proposal_id: id } };
    try {
      return await unwrap(api.POST('/api/v1/proposals/{proposal_id}/accept', { params }));
    } catch (error) {
      if (isRefusal(error)) throw error;
      const proposal = await readAgain().catch(() => null);
      throw new LostAnswerError(error, proposal !== null);
    }
  }

  const { mutate } = useMutation({
    mutationKey,
    /** `seen` is the effect the person has read; null finishes a change that stands already. */
    mutationFn: async (seen: Schemas['Effect'] | null): Promise<Answer> => {
      if (seen === null) return { proposal: await send(), at: Date.now() };
      const proposal = await readAgain();
      const isAsSeen = proposal.status === 'pending' && isSameEffect(proposal.effect, seen);
      return { proposal: isAsSeen ? await send() : proposal, at: Date.now() };
    },
    onSuccess: ({ proposal }) => client.setQueryData(keys.proposal(id), proposal),
    // It moves the program, and other proposals are calculated again under the same ID.
    onSettled: () => {
      for (const queryKey of [keys.proposals, keys.changes, keys.program])
        void client.invalidateQueries({ queryKey });
    },
  });
  const filters = { mutationKey };
  const last = useMutationState({
    filters,
    select: ({ state }) => state as MutationState<Answer, Error, Schemas['Effect'] | null>,
  }).at(-1);
  const isRetry = last?.variables === null;
  return {
    accept: (seen: Schemas['Effect'] | null) => {
      // Asked of the cache, because a second press can come before the button is drawn disabled.
      if (client.isMutating(filters) === 0) mutate(seen);
    },
    isPending: last?.status === 'pending',
    error: last?.error ?? null,
    /** When a change was last tried again, once the API has answered. */
    tried: isRetry && last?.data ? last.data.at : null,
  };
}

export function isSameEffect(one: Schemas['Effect'], other: Schemas['Effect']): boolean {
  return JSON.stringify(one) === JSON.stringify(other);
}

/** An answer the API gave on purpose. After any other failure the write can be going on. */
function isRefusal(error: unknown): boolean {
  if (hasCode(error, 'hevy_unavailable')) return true;
  return error instanceof ApiError && error.body !== null && error.status < 500;
}
