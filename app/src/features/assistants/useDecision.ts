import { useQueryClient, type QueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { ApiError, isNotFound } from '@/api/errors';
import { isRefusal, LostAnswerError } from '@/api/lostAnswer';
import { keys, type ShownRequest } from '@/api/queries';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';
import { useLastingMutation } from '@/api/useLastingMutation';

import { forgetRequest, giveBackRequest } from './keptRequest';
import { leadsTo } from './leadsTo';

type Decided = { shown: ShownRequest; approve: boolean };

/** `elsewhere` is an answer with an address that the request did not name. */
export type Outcome = 'approved' | 'refused' | 'elsewhere' | 'gone' | 'lost';

/** The API says that the request is unknown, out of date or decided, or that its handle is none. */
export function isGone(error: unknown): boolean {
  return isNotFound(error) || (error instanceof ApiError && error.status === 422 && !!error.body);
}

/**
 * Decides once about `request`, the one the page is about; null when it has none any more. What is
 * decided is what is shown, with its own handle, and never what the tab keeps by then.
 */
export function useDecision(request: string | null) {
  const client = useQueryClient();
  const { send, last, isPending, error } = useLastingMutation({
    mutationKey: keys.decidingRequest,
    mutationFn: decide,
  });
  const about = last?.variables?.shown;
  const isAbout = request === null || about?.request === request;
  const isLost = error instanceof LostAnswerError;
  const outcome: Outcome | null = isLost ? 'lost' : (last?.data ?? null);
  return {
    decide: (approve: boolean, shown: ShownRequest) => {
      if (!isDecided(client, shown.request)) send({ shown, approve });
    },
    isPending,
    outcome: isAbout ? outcome : null,
    host: about?.asked.redirect_host ?? '',
    refusal: isAbout && !isLost ? error : null,
  };
}

export type Decision = ReturnType<typeof useDecision>;

/** Asked of the cache, because a second press can come before the buttons are gone. */
function isDecided(client: QueryClient, request: string): boolean {
  const sent = client.getMutationCache().findAll({ mutationKey: keys.decidingRequest });
  return sent.some(({ state }) => {
    const { shown } = state.variables as Decided;
    const isOpen = state.status === 'error' && !(state.error instanceof LostAnswerError);
    return shown.request === request && !isOpen;
  });
}

async function decide({ shown: { request, asked }, approve }: Decided): Promise<Outcome> {
  // Before it is sent, so that a reload does not offer what may have been decided.
  forgetRequest(request);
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
    if (typeof answer.redirect_to === 'string') return answer.redirect_to;
    throw new Error('The answer to a decision has no address');
  } catch (error) {
    if (isGone(error)) return null;
    if (!isRefusal(error)) throw new LostAnswerError(error, false);
    giveBackRequest(body.request);
    throw error;
  }
}
