import { expect, test } from 'vitest';

import { t } from '@/i18n/t';

import { describeUndo } from './describeUndo';

const written = {
  session: 'squat',
  hevy: 'written',
  failure: null,
  written_at: null,
  created: false,
  differed: false,
} as const;

test('an undo says what comes back and what does not', () => {
  expect(describeUndo({ routines: [written], workout_id: '1' })).toEqual([
    t('undo.program'),
    t('undo.routines'),
    t('undo.edits'),
    t('undo.notRestored'),
    t('undo.workout'),
  ]);
});

test('an undo of a change without routines or a workout does not speak of them', () => {
  expect(describeUndo({ routines: [], workout_id: null })).toEqual([t('undo.program')]);
});
