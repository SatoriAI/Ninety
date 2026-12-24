import { expect, test } from 'vitest';

import { EMPTY_DRAFT, type Offer } from './draft';
import { readKept } from './keptDraft';

const defaults = (unit: 'kg' | 'lb') => ({
  bar: { amount: '20', unit },
  plates: [],
  tm_ratio: 90,
  supplemental: 'none',
  warmup: true,
  rounding: 'down' as const,
});
const OFFER: Offer = {
  program: '531',
  revision: 1,
  tracks: [{ track: 'squat', lift: 'squat', name: 'Squat' }],
  sessions: [],
  weeks: [1, 2].map((week) => ({ week, judged: true })),
  tm_ratios: [90],
  supplementals: ['none'],
  warmup: 'default_on',
  roundings: ['down'],
  estimate_max_reps: 10,
  defaults: [defaults('kg'), defaults('lb')],
};
const squat = { method: 'estimated_1rm', weight: '82,5', reps: '5' } as const;

test('what was typed is read back as it was typed', () => {
  const draft = { unit: 'lb', week: 2, lifts: { squat }, samples: false };
  expect(readKept(OFFER, JSON.stringify(draft))).toEqual(draft);
});

test('what this program has no field for is left out', () => {
  const kept = { unit: 'stone', week: 9, lifts: { squat, curl: squat }, samples: true };
  expect(readKept(OFFER, JSON.stringify(kept))).toEqual({ ...EMPTY_DRAFT, lifts: { squat } });
});

test.each([
  null,
  'not JSON',
  '[]',
  '"text"',
  '{"lifts":{"squat":{"method":"guess","weight":"1","reps":""}}}',
  '{"lifts":{"squat":{"method":"direct","weight":1,"reps":""}}}',
  '{"lifts":{"squat":null}}',
])('nothing is carried over from %s', (kept) => {
  expect(readKept(OFFER, kept)).toEqual(EMPTY_DRAFT);
});
