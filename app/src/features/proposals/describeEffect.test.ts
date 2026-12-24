import { expect, test } from 'vitest';

import type { components } from '@/api/schema';

import {
  describePreferences,
  describeResults,
  describeVerdict,
  replacesRoutines,
} from './describeEffect';
import { readStatus } from './readStatus';

const lb = (amount: string) => ({ amount, unit: 'lb' }) as const;
const plan = { session: 'squat', name: 'Squat', exercises: [] };

test('a lift that moved is named with what became of its week', () => {
  const verdict = { track: 'squat', outcome: 'complete_missed', held: null, explanation: null };
  expect(describeVerdict({ ...verdict, outcome: 'complete_missed' })).toBe(
    'Squat: week completed with missed reps',
  );
});

test('a lift that is held is explained with the line of the API, or else with the reason', () => {
  const held = { track: 'bench_press', outcome: null, held: 'partial' } as const;
  const explanation = '2 of 3 main sets logged:  bench press stays in week 1';
  expect(describeVerdict({ ...held, explanation })).toBe(
    `Bench press stays where it is: ${explanation}`,
  );
  expect(describeVerdict({ ...held, explanation: null })).toBe(
    'Bench press stays where it is: not every main set was logged',
  );
});

test('a judged week quotes its AMRAP set and its missed set as they were logged', () => {
  const amrap = { position: 3, weight: lb('225.50'), reps: 8, prescribed_reps: 5 };
  const missed = { position: 2, weight: lb('205'), reps: 3, prescribed_reps: 5 };
  expect(
    describeResults([
      { week: 1, outcome: 'complete_missed', amrap, missed },
      { week: 2, outcome: 'skipped', amrap: null, missed: null },
    ]),
  ).toEqual([
    'Week 1: completed with missed reps',
    'AMRAP set 3: 225.50 lb, 8 reps, 5 planned',
    'Missed reps in set 2: 205 lb, 3 reps, 5 planned',
    'Week 2: skipped',
  ]);
});

test('settings are listed as they are, and an unknown one as it came', () => {
  const preferences: components['schemas']['Preferences'] = {
    bar: lb('45.00'),
    plates: [
      { weight: lb('45'), pairs: null },
      { weight: lb('2.50'), pairs: null },
    ],
    tm_ratio: 85,
    supplemental: 'widowmaker',
    warmup: false,
    rounding: 'down',
  };
  expect(describePreferences(preferences)).toEqual([
    'Bar: 45.00 lb',
    'Plates: 45 lb, 2.50 lb',
    'Training max: 85% of a one-rep max',
    'Supplemental work: widowmaker',
    'Warm-up sets: no',
    'Rounding: down',
  ]);
});

test('only a routine that Hevy holds is replaced', () => {
  const created = { session: 'squat', name: 'Squat', before: null, after: plan };
  const effect = { verdicts: [], tracks: [], preferences: null };
  expect(replacesRoutines({ ...effect, routines: [created] })).toBe(false);
  expect(replacesRoutines({ ...effect, routines: [created, { ...created, before: plan }] })).toBe(
    true,
  );
});

test('a status in the address counts only when it is one', () => {
  expect(readStatus('stale')).toBe('stale');
  for (const param of ['made-up', ['stale'], '', undefined]) expect(readStatus(param)).toBeNull();
});
