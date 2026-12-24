import { expect, test } from 'vitest';

import { t } from './t';

test('a value takes its place in the sentence', () => {
  expect(t('home.deletion', { date: '23 January 2027' })).toContain('deleted on 23 January 2027.');
});
