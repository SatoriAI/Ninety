import { expect, test } from 'vitest';

import { formatDate } from './formatDate';

test('a date is written out, so that day and month cannot be confused', () => {
  expect(formatDate('2027-01-23T12:00:00Z', 'en-GB')).toBe('23 January 2027');
});
