import { api } from '@/api/client';
import { ApiError } from '@/api/errors';
import { isRefusal, LostAnswerError } from '@/api/lostAnswer';
import { keys } from '@/api/queries';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';
import { useLastingMutation } from '@/api/useLastingMutation';

import { keepRequest, takeRequest } from './keptRequest';
import { leadsTo } from './leadsTo';

type Asked = components['schemas']['AssistantRequest'];
type Decided = { request: string; approve: boolean; asked: Asked };

/** `elsewhere` is an answer with an address that the request did not name. */
export type Outcome = 'approved' | 'refused' | 'elsewhere' | 'gone' | 'lost';

/** The request is unknown, out of date or decided, or its handle is none. */
export function isGone(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 422);
}

/**
 * Decides once. The handle is taken before it is sent, so neither a second press nor a reload has
 * one to send, and it is given back only when the API says that it decided nothing.
 */
export function useDecision() {
  const { send, last, isPending, error } = useLastingMutation({
    mutationKey: keys.decidingRequest,
    mutationFn: decide,
  });
  const isLost = error instanceof LostAnswerError;
  const outcome: Outcome | null = isLost ? 'lost' : (last?.data ?? null);
  return {
    decide: (approve: boolean, asked: Asked) => {
      const request = takeRequest();
      if (request !== null) send({ request, approve, asked });
    },
    isPending,
    outcome,
    host: last?.variables?.asked.redirect_host ?? '',
    refusal: isLost ? null : error,
  };
}

export type Decision = ReturnType<typeof useDecision>;

async function decide({ request, approve, asked }: Decided): Promise<Outcome> {
  const redirectTo = await ask({ request, approve });
  if (redirectTo === null) return 'gone';
  if (!leadsTo(redirectTo, asked.redirect_uri)) return 'elsewhere';
  // Followed here, so that the address and the code in it are kept by nothing. This page gives its
  // place in the history to it.
  location.replace(redirectTo);
  return approve ? 'approved' : 'refused';
}

async function ask(body: components['schemas']['AssistantDecision']): Promise<string | null> {
  try {
    const answer = await unwrap(api.POST('/api/v1/assistant-requests/decision', { body }));
    return answer.redirect_to;
  } catch (error) {
    if (isGone(error)) return null;
    if (!isRefusal(error)) throw new LostAnswerError(error, false);
    keepRequest(body.request);
    throw error;
  }
}
