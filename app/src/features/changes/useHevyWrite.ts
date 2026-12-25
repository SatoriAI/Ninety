import {
  useMutation,
  useMutationState,
  useQueryClient,
  type MutationState,
  type QueryClient,
} from '@tanstack/react-query';

import { api } from '@/api/client';
import { ApiError, hasCode } from '@/api/errors';
import { keys, readChange, readProposal } from '@/api/queries';
import { unwrap } from '@/api/unwrap';

/** What the person has read, asked for once more right before it is sent. */
type Check = () => Promise<boolean>;
type Answer = { at: number; /** The undo that was made. */ made?: string };

/** One of the two operations that write into Hevy, on one record. */
export type HevyWrite = {
  key: readonly string[];
  send: (client: QueryClient) => Promise<string | undefined>;
  /** Reads the record it is about, so that the screen shows how it stands. */
  readAgain: (client: QueryClient) => Promise<unknown>;
};

/** It was sent, and nobody heard what became of it. */
export class LostAnswerError extends Error {
  /** Whether the record was read again since, so that the screen shows how it stands. */
  readonly readAgain: boolean;
  /** When the answer was given up. */
  readonly at = Date.now();

  constructor(cause: unknown, readAgain: boolean) {
    super('Nobody knows what became of a write', { cause });
    this.name = 'LostAnswerError';
    this.readAgain = readAgain;
  }
}

/** Nothing was undone, because a newer change was made. The change was read again since. */
export class NotTheLastError extends Error {
  constructor() {
    super('Only the last change can be undone');
    this.name = 'NotTheLastError';
  }
}

/** Accepts a proposal, or finishes the change it became. */
export function accepting(id: string): HevyWrite {
  return {
    key: keys.accepting(id),
    send: async (client) => {
      const params = { path: { proposal_id: id } };
      const accept = api.POST('/api/v1/proposals/{proposal_id}/accept', { params });
      client.setQueryData(keys.proposal(id), await unwrap(accept));
      return undefined;
    },
    readAgain: (client) => readProposalInto(client, id),
  };
}

/** Undoes a change, or finishes the undo that was made of it. */
export function undoing(id: string): HevyWrite {
  return {
    key: keys.undoing(id),
    send: async (client) => {
      const params = { path: { change_id: id } };
      const asked = unwrap(api.POST('/api/v1/changes/{change_id}/undo', { params }));
      const undo = await asked.catch(async (error: unknown) => {
        if (!hasCode(error, 'change_not_undoable')) throw error;
        const now = await readChangeInto(client, id).catch(() => null);
        throw now?.can_undo === false ? new NotTheLastError() : error;
      });
      client.setQueryData(keys.change(undo.id), undo);
      return undo.id;
    },
    readAgain: (client) => readChangeInto(client, id),
  };
}

export async function readProposalInto(client: QueryClient, id: string) {
  const proposal = await readProposal(id);
  client.setQueryData(keys.proposal(id), proposal);
  return proposal;
}

export async function readChangeInto(client: QueryClient, id: string) {
  const change = await readChange(id);
  client.setQueryData(keys.change(id), change);
  return change;
}

/**
 * Sends a write into Hevy. The request belongs to the record and not to the screen, so leaving drops
 * nothing and coming back finds it. It is never sent again unless somebody asks.
 */
export function useHevyWrite({ key, send, readAgain }: HevyWrite) {
  const client = useQueryClient();

  const { mutate } = useMutation({
    mutationKey: key,
    /** Without a check it finishes what stands already. */
    mutationFn: async (check: Check | null): Promise<Answer> => {
      if (check && !(await check())) return { at: Date.now() };
      try {
        return { made: await send(client), at: Date.now() };
      } catch (error) {
        if (isRefusal(error)) throw error;
        const wasRead = await readAgain(client).then(
          () => true,
          () => false,
        );
        throw new LostAnswerError(error, wasRead);
      }
    },
    // It moves the program, and proposals are calculated again under the same ID.
    onSettled: () => {
      for (const queryKey of [keys.proposals, keys.changes, keys.program])
        void client.invalidateQueries({ queryKey });
    },
  });
  const filters = { mutationKey: key };
  const last = useMutationState({
    filters,
    select: ({ state }) => state as MutationState<Answer, Error, Check | null>,
  }).at(-1);
  const isRetry = last?.variables === null;
  return {
    /** `onMade` is told of an undo while the screen that asked for it is still open. */
    write: (check: Check | null, onMade?: (id: string) => void) => {
      // Asked of the cache, because a second press can come before the button is drawn disabled.
      if (client.isMutating(filters) > 0) return;
      mutate(check, { onSuccess: ({ made }) => made !== undefined && onMade?.(made) });
    },
    isPending: last?.status === 'pending',
    error: last?.error ?? null,
    /** When a change was last tried again, once the API has answered. */
    tried: isRetry && last?.data ? last.data.at : null,
  };
}

/** An answer the API gave on purpose. After any other failure the write can be going on. */
function isRefusal(error: unknown): boolean {
  if (error instanceof NotTheLastError || hasCode(error, 'hevy_unavailable')) return true;
  return error instanceof ApiError && error.body !== null && error.status < 500;
}
