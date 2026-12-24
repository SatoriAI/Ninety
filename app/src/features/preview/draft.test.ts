import { expect, test } from 'vitest';

import { t } from '@/i18n/t';

import {
  preferencesOf,
  readDraft,
  sampleRequest,
  withLift,
  withSamplesOf,
  type Draft,
  type Offer,
} from './draft';

const defaults = (unit: 'kg' | 'lb', bar: string) => ({
  bar: { amount: bar, unit },
  plates: [],
  tm_ratio: 90,
  supplemental: 'none',
  warmup: true,
  rounding: 'down' as const,
});

const OFFER: Offer = {
  program: '531',
  revision: 1,
  tracks: [
    { track: 'bench_press', lift: 'bench_press', name: 'Bench press' },
    { track: 'squat', lift: 'squat', name: 'Squat' },
  ],
  sessions: [],
  weeks: [{ week: 1, judged: true }],
  tm_ratios: [90],
  supplementals: ['none'],
  warmup: 'default_on',
  roundings: ['down'],
  estimate_max_reps: 10,
  defaults: [defaults('kg', '20'), defaults('lb', '45')],
};
const EMPTY: Draft = { unit: 'lb', week: 3, lifts: {}, samples: false };

test('what was typed becomes one entry per lift, in the unit and with its defaults', () => {
  const bench = withLift(EMPTY, 'bench_press', { method: 'estimated_1rm', weight: '200,5' });
  const both = withLift(bench, 'squat', { weight: '285.00' });
  expect(readDraft(OFFER, withLift(both, 'bench_press', { reps: '5' }), t)).toEqual({
    request: {
      program: '531',
      preferences: OFFER.defaults[1],
      training_maxes: {
        bench_press: {
          method: 'estimated_1rm',
          weight: { amount: '200.5', unit: 'lb' },
          reps: 5,
        },
        squat: { method: 'direct', weight: { amount: '285.00', unit: 'lb' } },
      },
      week: 3,
    },
  });
});

test('everything that is not a number is named at once, and nothing is sent', () => {
  const draft = withLift(EMPTY, 'bench_press', { method: 'estimated_1rm', weight: 'heavy' });
  expect(readDraft(OFFER, draft, t)).toEqual({
    problems: {
      'lift.bench_press': [t('preview.notAWeight')],
      'reps.bench_press': [t('preview.noReps')],
      'lift.squat': [t('preview.noWeight')],
    },
  });
});

test('reps typed for another method are kept and not read', () => {
  const typed = { method: 'tested_1rm', weight: '100', reps: 'many' } as const;
  const draft = withLift(withLift(EMPTY, 'bench_press', typed), 'squat', { weight: '100' });
  expect(draft.lifts.bench_press).toEqual(typed);
  expect(readDraft(OFFER, draft, t)).toHaveProperty('request.training_maxes.bench_press', {
    method: 'tested_1rm',
    weight: { amount: '100', unit: 'lb' },
  });
});

test('the samples are asked for without training maxes', () => {
  expect(sampleRequest(OFFER, withLift(EMPTY, 'squat', { weight: '1' }))).toMatchObject({
    training_maxes: null,
    week: 3,
  });
});

test('the samples of a plan are entered as they are written, until somebody changes one', () => {
  const weight = { amount: '110.50', unit: 'lb' } as const;
  const plan = { tracks: [{ track: 'squat', training_max: { weight, explanation: '' } }] };
  const filled = withSamplesOf(EMPTY, plan);
  expect(filled.lifts).toEqual({ squat: { method: 'direct', weight: '110.50', reps: '' } });
  expect(filled.samples).toBe(true);
  expect(withLift(filled, 'squat', { weight: '111' }).samples).toBe(false);
});

test('a unit the program has no defaults for is an error, not a guess', () => {
  expect(() => preferencesOf({ ...OFFER, defaults: [] }, 'kg')).toThrow('no defaults in kg');
});
