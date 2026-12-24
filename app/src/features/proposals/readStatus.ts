import type { ProposalStatus } from '@/api/queries';

export const STATUSES = [
  'pending',
  'applied',
  'rejected',
  'stale',
] as const satisfies ProposalStatus[];

/** The status a route parameter asks for; null, which is every status, for anything else. */
export function readStatus(param: string | string[] | undefined): ProposalStatus | null {
  return STATUSES.find((status) => status === param) ?? null;
}
