import { infiniteQueryOptions, queryOptions } from '@tanstack/react-query';

import { api } from './client';
import { hasCode } from './errors';
import type { components } from './schema';
import { unwrap } from './unwrap';

export type ProposalStatus = components['schemas']['ProposalStatus'];

export const keys = {
  health: ['health'],
  programs: ['programs'],
  session: ['session'],
  program: ['program'],
  settings: ['settings'],
  proposals: ['proposals'],
  proposalList: (status: ProposalStatus | null) => ['proposals', 'list', status],
  proposal: (id: string) => ['proposals', 'one', id],
  changes: ['changes'],
  changeList: ['changes', 'list'],
  change: (id: string) => ['changes', 'one', id],
  workouts: ['workouts'],
  workoutList: ['workouts', 'list'],
  workout: (id: string) => ['workouts', 'one', id],
  /** Requests that go on when their screen is left, and that it finds again. */
  proposing: ['proposing'],
  accepting: (id: string) => ['accepting', id],
  rejecting: (id: string) => ['rejecting', id],
  undoing: (id: string) => ['undoing', id],
  /** Whatever is asked about one workout. */
  judging: (id: string) => ['judging', id],
  recalculating: (id: string) => ['judging', id, 'again'],
  counting: (id: string) => ['judging', id, 'by hand'],
  dryRunning: (id: string) => ['judging', id, 'dry'],
  simulating: ['simulating'],
  lookingForNew: ['looking for new'],
  changingSettings: ['changing settings'],
  deletingAccount: ['deleting account'],
  assistants: ['assistants'],
  assistantRequest: (request: string) => ['assistant request', request],
  decidingRequest: ['deciding request'],
  endingAccess: ['ending access'],
} as const;

export function healthQuery() {
  return queryOptions({
    queryKey: keys.health,
    queryFn: ({ signal }) => unwrap(api.GET('/health', { signal })),
  });
}

export function programsQuery() {
  return queryOptions({
    queryKey: keys.programs,
    queryFn: ({ signal }) => unwrap(api.GET('/api/v1/programs', { signal })),
  });
}

export function sessionQuery() {
  return queryOptions({
    queryKey: keys.session,
    queryFn: ({ signal }) => unwrap(api.GET('/api/v1/session', { signal })),
  });
}

export function readSettings(signal?: AbortSignal) {
  return unwrap(api.GET('/api/v1/settings', { signal }));
}

export function settingsQuery() {
  return queryOptions({
    queryKey: keys.settings,
    queryFn: ({ signal }) => readSettings(signal),
  });
}

/** The program of the account; null before it has one. */
export function programQuery() {
  return queryOptions({
    queryKey: keys.program,
    queryFn: async ({ signal }) => {
      try {
        return await unwrap(api.GET('/api/v1/program', { signal }));
      } catch (error) {
        if (hasCode(error, 'no_program')) return null;
        throw error;
      }
    },
  });
}

/** Proposals, newest first, page by page; `null` is every status. */
export function proposalsQuery(status: ProposalStatus | null) {
  return infiniteQueryOptions({
    queryKey: keys.proposalList(status),
    queryFn: ({ signal, pageParam }) => {
      const query = { status, cursor: pageParam };
      return unwrap(api.GET('/api/v1/proposals', { params: { query }, signal }));
    },
    initialPageParam: null as string | null,
    getNextPageParam: ({ next_cursor }) => next_cursor,
    select: ({ pages }) => pages.flatMap(({ items }) => items),
  });
}

export function readProposal(id: string, signal?: AbortSignal) {
  const params = { path: { proposal_id: id } };
  return unwrap(api.GET('/api/v1/proposals/{proposal_id}', { params, signal }));
}

export function proposalQuery(id: string) {
  return queryOptions({
    queryKey: keys.proposal(id),
    queryFn: ({ signal }) => readProposal(id, signal),
  });
}

/** Changes, newest first, page by page. */
export function changesQuery() {
  return infiniteQueryOptions({
    queryKey: keys.changeList,
    queryFn: ({ signal, pageParam }) => {
      const query = { cursor: pageParam };
      return unwrap(api.GET('/api/v1/changes', { params: { query }, signal }));
    },
    initialPageParam: null as string | null,
    getNextPageParam: ({ next_cursor }) => next_cursor,
    select: ({ pages }) => pages.flatMap(({ items }) => items),
  });
}

export function readChange(id: string, signal?: AbortSignal) {
  const params = { path: { change_id: id } };
  return unwrap(api.GET('/api/v1/changes/{change_id}', { params, signal }));
}

export function changeQuery(id: string) {
  return queryOptions({
    queryKey: keys.change(id),
    queryFn: ({ signal }) => readChange(id, signal),
  });
}

/** What became of each workout, the last one recorded first, page by page. */
export function workoutsQuery() {
  return infiniteQueryOptions({
    queryKey: keys.workoutList,
    queryFn: ({ signal, pageParam }) => {
      const query = { cursor: pageParam };
      return unwrap(api.GET('/api/v1/workouts', { params: { query }, signal }));
    },
    initialPageParam: null as string | null,
    getNextPageParam: ({ next_cursor }) => next_cursor,
    select: ({ pages }) => pages.flatMap(({ items }) => items),
  });
}

export function readWorkout(id: string, signal?: AbortSignal) {
  const params = { path: { workout_id: id } };
  return unwrap(api.GET('/api/v1/workouts/{workout_id}', { params, signal }));
}

export function workoutQuery(id: string) {
  return queryOptions({
    queryKey: keys.workout(id),
    queryFn: ({ signal }) => readWorkout(id, signal),
  });
}

/** The assistants the account connected, newest first, page by page. */
export function assistantsQuery() {
  return infiniteQueryOptions({
    queryKey: keys.assistants,
    queryFn: ({ signal, pageParam }) => {
      const query = { cursor: pageParam };
      return unwrap(api.GET('/api/v1/assistants', { params: { query }, signal }));
    },
    initialPageParam: null as string | null,
    getNextPageParam: ({ next_cursor }) => next_cursor,
    select: ({ pages }) => pages.flatMap(({ items }) => items),
  });
}

const ASKED_AGAIN_MS = 60_000;

/** What is on the consent screen, with the handle it was read by, so that no other is decided. */
export type ShownRequest = { request: string; asked: components['schemas']['AssistantRequest'] };

/**
 * What an assistant asks for. It is asked again while it is on the screen, because only the API
 * knows when it is out of date: the clock of the device can be wrong.
 */
export function assistantRequestQuery(request: string) {
  return queryOptions({
    queryKey: keys.assistantRequest(request),
    queryFn: async ({ signal }): Promise<ShownRequest> => {
      const body = { request };
      const asked = await unwrap(api.POST('/api/v1/assistant-requests/lookup', { body, signal }));
      return { request, asked };
    },
    refetchInterval: ASKED_AGAIN_MS,
  });
}
