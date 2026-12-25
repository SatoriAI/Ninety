import { expect, test } from 'vitest';

import type { components } from '@/api/schema';
import { en } from '@/i18n/en';

import { describeRoutines, isWaitingForHevy } from './describeWrite';

type Schemas = components['schemas'];
type Write = Schemas['RoutineWrite'];

const plan = { session: 'squat', name: 'Squat', exercises: [] };
const PENDING: Write = {
  session: 'squat',
  hevy: 'pending',
  failure: null,
  written_at: null,
  created: null,
  differed: null,
};

function changeWith(...routines: Write[]): Schemas['Change'] {
  const effect = {
    verdicts: [],
    tracks: [],
    preferences: null,
    routines: [{ session: 'squat', name: 'Squat', before: null, after: plan, replaces: false }],
  };
  return {
    id: '7',
    kind: 'skip',
    applied_by: 'user',
    created_at: '2026-12-24T12:00:00Z',
    proposal_id: '1',
    workout_id: null,
    effect,
    routines,
    undoes: null,
    undone_by: null,
    can_undo: false,
  };
}

function programOwedBy(change_id: string): Schemas['Program'] {
  const routine = { ...plan, hevy: 'pending', failure: null, written_at: null, change_id } as const;
  return {
    program: '531',
    revision: 1,
    demo: false,
    preferences: {
      bar: { amount: '20', unit: 'kg' },
      plates: [],
      tm_ratio: 90,
      supplemental: 'none',
      warmup: true,
      rounding: 'down',
    },
    standing: { cycle: 1, week: 1, tracks_ahead: 0, tracks: 1 },
    next_session: 'squat',
    tracks: [],
    routines: [routine],
  };
}

const sentencesFor = (write: Partial<Write>) =>
  describeRoutines(changeWith({ ...PENDING, ...write }), null)[0]?.sentences;

test.each<[Partial<Write>, string[]]>([
  [{ hevy: 'written', created: true, differed: false }, [en['write.created']]],
  [{ hevy: 'written', created: false, differed: false }, [en['write.replaced']]],
  [
    { hevy: 'written', created: false, differed: true },
    [en['write.replaced'], en['write.differed']],
  ],
  [{ hevy: 'written' }, [en['write.written']]],
  [{}, [en['write.pending']]],
])('%j is said as %j', (write, sentences) => {
  expect(sentencesFor(write)).toEqual(sentences);
});

test('every reason for a failure has a sentence of its own', () => {
  const reasons: Schemas['RoutineFailure'][] = [
    'hevy_routine_limit',
    'hevy_not_connected',
    'hevy_refused',
    'hevy_unavailable',
    'not_written_by_ninety',
    'taken_over',
  ];
  const said = reasons.map((failure) => sentencesFor({ hevy: 'failed', failure })?.join(' '));
  expect(new Set(said).size).toBe(6);
  for (const sentence of said) expect(sentence).toMatch(/^Not written.*\. .+\.$/);
});

test('a reason or a state nobody knows yet is printed as it came', () => {
  expect(sentencesFor({ hevy: 'failed', failure: 'hevy_moved' as 'hevy_refused' })).toEqual([
    'hevy_moved',
  ]);
  expect(sentencesFor({ hevy: 'queued' as 'pending' })).toEqual(['queued']);
});

test('a routine is owed until it is written or a newer change writes it', () => {
  const pending = changeWith(PENDING);
  const written = changeWith({ ...PENDING, hevy: 'written' });
  expect(describeRoutines(pending, programOwedBy('7'))).toMatchObject([
    { name: 'Squat', owed: true, takenBy: null },
  ]);
  expect(describeRoutines(pending, programOwedBy('8'))).toMatchObject([
    { owed: false, takenBy: '8', sentences: [en['failure.taken_over']] },
  ]);
  expect(describeRoutines(written, programOwedBy('8'))).toMatchObject([
    { owed: false, takenBy: null },
  ]);
  // Not known is not taken: trying again is always safe.
  expect(describeRoutines(pending, undefined)).toMatchObject([{ owed: true }]);
});

test('a routine that was taken over is not owed, also when nobody says by which change', () => {
  const taken = changeWith({ ...PENDING, hevy: 'failed', failure: 'taken_over' });
  expect(describeRoutines(taken, undefined)).toMatchObject([{ owed: false, takenBy: null }]);
});

test('an undo puts a routine back, and a change replaces it', () => {
  const undo = { ...changeWith({ ...PENDING, hevy: 'written', created: false }), undoes: '6' };
  expect(describeRoutines(undo, null)[0]?.sentences).toEqual([en['write.putBack']]);
});

test('only a pending routine that is still owed is waited for', () => {
  const failed = { ...PENDING, hevy: 'failed', failure: 'hevy_refused' } as const;
  expect(isWaitingForHevy(changeWith(PENDING), programOwedBy('7'))).toBe(true);
  expect(isWaitingForHevy(changeWith(PENDING), programOwedBy('8'))).toBe(false);
  expect(isWaitingForHevy(changeWith(failed), programOwedBy('7'))).toBe(false);
  expect(isWaitingForHevy(undefined, null)).toBe(false);
});
