import { expect, test } from 'vitest';

import type { components } from '@/api/schema';
import { slugName } from '@/i18n/slugName';

import { describeState, liftsToCount, nameWorkout } from './describeWorkout';

type Schemas = components['schemas'];

// Objects and not lists, so that a value the contract gains does not compile without a line here.
const HELD: Record<Schemas['WorkoutHeld'], true> = {
  not_ninety: true,
  stale: true,
  partial: true,
  off_plan: true,
  missed_reps: true,
  paused: true,
  awaiting_decision: true,
  no_program: true,
};
const STATUS: Record<Schemas['WorkoutStatus'], true> = {
  queued: true,
  held: true,
  proposed: true,
  counted: true,
  rejected: true,
  undone: true,
  failed: true,
};
const SOURCE: Record<Schemas['WorkoutSource'], true> = { hevy: true, demo: true };
const RESULT: Record<Schemas['SimulatedResult'], true> = {
  as_planned: true,
  missed_reps: true,
  partial: true,
};
const COUNTED: Record<Schemas['CountRequest']['outcome'], true> = {
  complete: true,
  complete_missed: true,
};

test.each([
  ['held', HELD],
  ['workoutStatus', STATUS],
  ['workoutSource', SOURCE],
  ['simulatedResult', RESULT],
  ['countOutcome', COUNTED],
] as const)('every value of %s has words of its own', (set, values) => {
  const said = Object.keys(values).map((value) => slugName(set, value));
  expect(said.filter((words, at) => words === Object.keys(values)[at])).toEqual([]);
  expect(new Set(said).size).toBe(said.length);
});

test('a held workout says why, and one that waits is not one that failed', () => {
  expect(describeState({ status: 'held', held: 'paused' })).toBe(
    'It moved no lift: Ninety was paused.',
  );
  expect(describeState({ status: 'queued', held: null })).toMatch(/keeps trying/);
  expect(describeState({ status: 'failed', held: null })).toMatch(/could not be read/);
});

test('a value nobody knows yet is printed as it came', () => {
  expect(describeState({ status: 'archived' as 'failed', held: null })).toBe('archived');
  expect(describeState({ status: 'held', held: 'too_early' as 'stale' })).toContain('too_early');
});

const verdict = {
  track: 'squat',
  name: 'Squat',
  outcome: null,
  held: 'partial',
  explanation: null,
} as const;

test('a workout is named with its lift and its start, where they are known', () => {
  const read = { source: 'hevy', started_at: '2026-12-24T12:00:00Z', verdicts: [verdict] } as const;
  expect(nameWorkout({ ...read, verdicts: [verdict] })).toMatch(
    /^From Hevy, Squat, 24 December 2026/,
  );
  expect(nameWorkout({ source: 'hevy', started_at: null, verdicts: [] })).toBe(
    'From Hevy, not read from Hevy yet',
  );
});

test('a workout is counted for the lifts it was judged for, and else for any of the program', () => {
  const program = {
    tracks: [
      { track: 'squat', name: 'Squat' },
      { track: 'deadlift', name: 'Deadlift' },
    ],
  };
  expect(liftsToCount({ verdicts: [verdict] }, program)).toEqual([
    { track: 'squat', name: 'Squat' },
  ]);
  expect(liftsToCount({ verdicts: [] }, program)).toEqual(program.tracks);
  expect(liftsToCount({ verdicts: [] }, undefined)).toEqual([]);
});
