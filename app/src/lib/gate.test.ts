import { expect, test } from 'vitest';

import { gate } from './gate';

const failure = new Error('no answer');
const isEmpty = (rows: string[]) => rows.length === 0;

test('a query without an answer yet is loading', () => {
  expect(gate({ data: undefined, error: null, isPending: true })).toEqual({ state: 'loading' });
});

test('a failure with nothing to show is an error', () => {
  expect(gate({ data: undefined, error: failure, isPending: false })).toEqual({
    state: 'error',
    error: failure,
  });
});

test('a failed background refetch keeps the data it had', () => {
  expect(gate({ data: ['row'], error: failure, isPending: false }, isEmpty)).toEqual({
    state: 'content',
    data: ['row'],
  });
});

test('an answer the caller calls empty is empty', () => {
  expect(gate({ data: [], error: null, isPending: false }, isEmpty)).toEqual({ state: 'empty' });
});

test('null is an answer, not a missing one', () => {
  expect(gate({ data: null, error: null, isPending: false })).toEqual({
    state: 'content',
    data: null,
  });
});
