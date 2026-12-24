import { expect, test } from 'vitest';

import { MOST_CHARACTERS, readReps, readWeight } from './typedNumber';

test.each([
  ['95', '95'],
  ['82.5', '82.5'],
  ['82,5', '82.5'],
  [' 100.00 ', '100.00'],
  ['12345678901234567890.10', '12345678901234567890.10'],
  ['0', '0'],
])('the weight %j is sent as %j', (typed, value) => {
  expect(readWeight(typed)).toEqual({ value });
});

test.each(['-5', '+5', '1e3', '1,000.5', '1.2.3', '.5', '5.', '95 kg', '9 5', '٩', 'NaN'])(
  '%j is not a weight',
  (typed) => {
    expect(readWeight(typed)).toEqual({ problem: 'preview.notAWeight' });
  },
);

test('a weight is as long as the API reads and no longer', () => {
  const longest = '9'.repeat(MOST_CHARACTERS);
  expect(readWeight(longest)).toEqual({ value: longest });
  expect(readWeight(`${longest}9`)).toEqual({ problem: 'preview.tooLong' });
});

test('an empty field is named as empty', () => {
  expect(readWeight(' ')).toEqual({ problem: 'preview.noWeight' });
  expect(readReps('')).toEqual({ problem: 'preview.noReps' });
});

test('reps are a whole number', () => {
  expect(readReps('5')).toEqual({ value: '5' });
  expect(readReps('5,5')).toEqual({ problem: 'preview.notReps' });
});

test('reps have at most four digits', () => {
  expect(readReps('9999')).toEqual({ value: '9999' });
  expect(readReps('10000')).toEqual({ problem: 'preview.tooLong' });
});
