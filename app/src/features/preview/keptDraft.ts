import { useState } from 'react';

import { isSessionOfTheTab } from '@/api/session';
import { tabStorage } from '@/lib/tabStorage';

import { EMPTY_DRAFT, METHODS, type Draft, type Offer, type TypedLift } from './draft';

const KEY = 'ninety.draft';

/** The numbers of the form, which outlive signing in: this tab keeps them until they are used. */
export function useKeptDraft(offer: Offer): [Draft, (next: Draft) => void] {
  const [draft, setDraft] = useState(() => readKept(offer, tabStorage.read(KEY)));
  function keep(next: Draft) {
    setDraft(next);
    // Nobody typed the samples, and carried over they would make a demo program unasked.
    if (next.samples) forgetDraft();
    else tabStorage.write(KEY, JSON.stringify(next));
  }
  return [draft, keep];
}

/** Not from a page that slept: by now the numbers can be those of the next person. */
export function forgetDraft(): void {
  if (isSessionOfTheTab()) tabStorage.remove(KEY);
}

/** What the tab kept, as far as this program has a field for it. Anything else is left out. */
export function readKept(offer: Offer, kept: string | null): Draft {
  const { unit, week, lifts } = asRecord(parse(kept));
  const typed = asRecord(lifts);
  const draft: Draft = { ...EMPTY_DRAFT, lifts: {} };
  draft.unit = offer.defaults.find(({ bar }) => bar.unit === unit)?.bar.unit ?? draft.unit;
  draft.week = offer.weeks.find((offered) => offered.week === week)?.week ?? draft.week;
  for (const { track } of offer.tracks) {
    const lift = readLift(asRecord(typed[track]));
    if (lift) draft.lifts[track] = lift;
  }
  return draft;
}

function readLift({ method, weight, reps }: Record<string, unknown>): TypedLift | null {
  const known = METHODS.find((one) => one === method);
  if (!known || typeof weight !== 'string' || typeof reps !== 'string') return null;
  return { method: known, weight, reps };
}

function parse(text: string | null): unknown {
  try {
    return JSON.parse(text ?? 'null');
  } catch {
    return null;
  }
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null ? { ...value } : {};
}
