import { expect, test } from 'vitest';

import { ApiError, UnreachableError } from '@/api/errors';

import { FIELD, liftField, problemsOf, repsField, withoutProblemsOf } from './problems';

const TRACKS = ['bench_press', 'squat'];
const refusal = (fields: Record<string, string[]>) =>
  new ApiError(422, { detail: 'The request is not valid.', codes: ['invalid_request'], fields });

test.each([
  ['week', FIELD.week],
  ['preferences.plates', FIELD.unit],
  ['preferences.bar.amount', FIELD.unit],
  ['training_maxes.squat', liftField('squat')],
  ['training_maxes.squat.direct.weight.amount', liftField('squat')],
  ['training_maxes.bench_press.estimated_1rm.reps', repsField('bench_press')],
  ['training_maxes', FIELD.form],
  ['training_maxes.curl', FIELD.form],
  ['program', FIELD.form],
  ['made_up', FIELD.form],
])('what the API says about %s is shown beside %s', (path, field) => {
  expect(problemsOf(refusal({ [path]: ['is wrong'] }), TRACKS)).toEqual({ [field]: ['is wrong'] });
});

test('every sentence about one field is kept, in order', () => {
  const fields = { 'preferences.bar': ['first', 'second'], 'preferences.plates': ['third'] };
  expect(problemsOf(refusal(fields), TRACKS)).toEqual({ unit: ['first', 'second', 'third'] });
});

test('a change takes away what was said about its field and about the whole form', () => {
  const problems = { week: ['late'], [liftField('squat')]: ['light'], [FIELD.form]: ['odd'] };
  expect(withoutProblemsOf(problems, [FIELD.week])).toEqual({ [liftField('squat')]: ['light'] });
});

test('a failure that names no field gives no problems', () => {
  expect(problemsOf(new UnreachableError(null), TRACKS)).toEqual({});
  expect(problemsOf(new ApiError(502, '<html>'), TRACKS)).toEqual({});
  expect(problemsOf(null, TRACKS)).toEqual({});
});
