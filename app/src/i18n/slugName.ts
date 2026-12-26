import { en } from './en';
import { t, type MessageKey } from './t';

type ClosedSet =
  | 'actor'
  | 'countOutcome'
  | 'failure'
  | 'held'
  | 'hevyWrite'
  | 'outcome'
  | 'program'
  | 'proposalKind'
  | 'proposalOrigin'
  | 'proposalState'
  | 'proposalStatus'
  | 'rounding'
  | 'setRole'
  | 'simulatedResult'
  | 'supplemental'
  | 'workoutSource'
  | 'workoutStatus';

/** The name of a slug the API returned. A slug this build does not know is printed as it came. */
export function slugName(set: ClosedSet, slug: string): string {
  const key = `${set}.${slug}`;
  return isMessageKey(key) ? t(key) : slug;
}

function isMessageKey(key: string): key is MessageKey {
  return Object.hasOwn(en, key);
}
