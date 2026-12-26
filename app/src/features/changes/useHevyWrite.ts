import { useQueryClient, type QueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { hasCode } from '@/api/errors';
import { isRefusal, LostAnswerError } from '@/api/lostAnswer';
import { keys, readChange, readProposal } from '@/api/queries';
import { unwrap } from '@/api/unwrap';
import { useLastingMutation } from '@/api/useLastingMutation';

/** What the person has read, asked for once more right before it is sent. */
type Check = () => Promise<boolean>;
type Answer<Made> = { at: number; made?: Made };

/** An operation that writes into Hevy or prepares it. What it makes is mostly known by its ID. */
export type HevyWrite<Made = string> = {
  key: readonly string[];
  /** What must not be on its way at the same time, when that is more than this. */
  apartFrom?: readonly string[];
  send: (client: QueryClient) => Promise<Made | undefined>;
  /** Reads the record it is about, so that the screen shows how it stands. None without an ID. */
  readAgain?: (client: QueryClient) => Promise<unknown>;
};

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
export function useHevyWrite<Made = string>({ key, apartFrom, send, readAgain }: HevyWrite<Made>) {
  const client = useQueryClient();
  const request = useLastingMutation({
    mutationKey: key,
    apartFrom,
    /** Without a check it finishes what stands already. */
    mutationFn: async (check: Check | null): Promise<Answer<Made>> => {
      if (check && !(await check())) return { at: Date.now() };
      try {
        return { made: await send(client), at: Date.now() };
      } catch (error) {
        if (error instanceof NotTheLastError || isRefusal(error)) throw error;
        if (!readAgain) throw new LostAnswerError(error, false);
        const wasRead = await readAgain(client).then(
          () => true,
          () => false,
        );
        throw new LostAnswerError(error, wasRead);
      }
    },
    // It moves the program, and proposals are calculated again under the same ID.
    onSettled: () => {
      for (const queryKey of [keys.proposals, keys.changes, keys.program, keys.workouts])
        void client.invalidateQueries({ queryKey });
    },
  });
  const { last, isPending, error } = request;
  const answer = last?.data ?? null;
  return {
    /** `onMade` is told what was made while the screen that asked for it is still open. */
    write: (check: Check | null, onMade?: (made: Made) => void) =>
      request.send(check, ({ made }) => made !== undefined && onMade?.(made)),
    isPending,
    error,
    /** When the API last answered, whatever it said. */
    answeredAt: answer?.at ?? null,
    made: answer?.made ?? null,
    /** When something was last made, once the API has answered. */
    madeAt: answer?.made === undefined ? null : answer.at,
    /** When a change was last tried again, once the API has answered. */
    tried: last?.variables === null && answer ? answer.at : null,
  };
}
