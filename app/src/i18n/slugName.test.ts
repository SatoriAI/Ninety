import { expect, test } from 'vitest';

import { slugName } from './slugName';

test('a slug has a name', () => {
  expect(slugName('program', '531')).toBe('5/3/1');
});

test('an unknown slug is printed as it came', () => {
  expect(slugName('setRole', 'cooldown')).toBe('cooldown');
});
