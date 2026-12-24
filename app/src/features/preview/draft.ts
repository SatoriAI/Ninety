import type { components } from '@/api/schema';
import type { Translate } from '@/i18n/t';

import { liftField, repsField, type Problems } from './problems';
import { readReps, readWeight } from './typedNumber';

type Schemas = components['schemas'];
export type Offer = Schemas['ProgramOffer'];
type Contract = Schemas['PreviewRequest'];
type Entry = NonNullable<Contract['training_maxes']>[string];
type Typed<E> = E extends { reps: number } ? Omit<E, 'reps'> & { reps: string } : E;
type TrainingMaxes = Record<string, Typed<Entry>>;

/** The contract's request with the reps as the digits that were typed. */
export type PreviewRequest = Omit<Contract, 'training_maxes'> & {
  training_maxes: TrainingMaxes | null;
};

export const METHODS = ['direct', 'tested_1rm', 'estimated_1rm'] as const;
export type Method = Entry['method'] & (typeof METHODS)[number];

/** One lift as typed. The reps are kept while a method that does not use them is chosen. */
export type TypedLift = { method: Method; weight: string; reps: string };
export type Draft = { unit: Schemas['Unit']; week: number; lifts: Record<string, TypedLift> };

const NOTHING_TYPED: TypedLift = { method: 'direct', weight: '', reps: '' };

export function typedLift(draft: Draft, track: string): TypedLift {
  return draft.lifts[track] ?? NOTHING_TYPED;
}

export function withLift(draft: Draft, track: string, change: Partial<TypedLift>): Draft {
  const lift = { ...typedLift(draft, track), ...change };
  return { ...draft, lifts: { ...draft.lifts, [track]: lift } };
}

/** The training maxes of a plan, entered as they are written there. */
export function withTrainingMaxesOf(draft: Draft, plan: Schemas['ProgramPreview']): Draft {
  const lifts = plan.tracks.map(({ track, training_max }): [string, TypedLift] => [
    track,
    { ...NOTHING_TYPED, weight: training_max.weight.amount },
  ]);
  return { ...draft, lifts: Object.fromEntries(lifts) };
}

/** The program's defaults for the chosen unit. The contract has an entry for each. */
export function preferencesOf(offer: Offer, unit: Schemas['Unit']): Schemas['Preferences'] {
  const preferences = offer.defaults.find(({ bar }) => bar.unit === unit);
  if (!preferences) throw new Error(`${offer.program} has no defaults in ${unit}`);
  return preferences;
}

/** Without training maxes, which asks for the program's samples. */
export function sampleRequest(offer: Offer, { unit, week }: Draft): PreviewRequest {
  const preferences = preferencesOf(offer, unit);
  return { program: offer.program, preferences, training_maxes: null, week };
}

/** The request for what was typed, or what in it is not a number, by field. */
export function readDraft(
  offer: Offer,
  draft: Draft,
  t: Translate,
): { request: PreviewRequest } | { problems: Problems } {
  const problems: Problems = {};
  const training_maxes: TrainingMaxes = {};
  for (const { track } of offer.tracks) {
    const { method, ...typed } = typedLift(draft, track);
    const amount = readWeight(typed.weight);
    if ('problem' in amount) problems[liftField(track)] = [t(amount.problem)];
    const weight = { amount: 'value' in amount ? amount.value : '', unit: draft.unit };
    if (method !== 'estimated_1rm') {
      training_maxes[track] = { method, weight };
      continue;
    }
    const reps = readReps(typed.reps);
    if ('problem' in reps) problems[repsField(track)] = [t(reps.problem)];
    else training_maxes[track] = { method, weight, reps: reps.value };
  }
  if (Object.keys(problems).length > 0) return { problems };
  return { request: { ...sampleRequest(offer, draft), training_maxes } };
}
