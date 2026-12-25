import { expect, test } from 'vitest';

import { en } from '@/i18n/en';
import type { MessageKey } from '@/i18n/t';

import { RETENTION } from './retention';
import { say } from './say';

const keys = (Object.keys(en) as MessageKey[]).filter((key) => key.startsWith('privacy.'));

test('no sentence of the privacy page writes a number itself', () => {
  expect(keys.filter((key) => /\d/.test(en[key]))).toEqual([]);
});

test.each(Object.entries(RETENTION))('%s is said once, as the table has it', (name, number) => {
  const naming = keys.filter((key) => en[key].includes(`{${name}}`));
  expect(naming).toHaveLength(1);
  for (const key of naming)
    expect(say(key)).toMatch(new RegExp(`\\b${number} (more )?(days|minutes)`));
});

test('nothing on the page is left to fill in', () => {
  expect(keys.filter((key) => /[{}]/.test(say(key)))).toEqual([]);
});

test('nothing says that a deletion removes everything, because the log keeps a number', () => {
  const about = (Object.keys(en) as MessageKey[]).filter(
    (key) => /delet/i.test(en[key]) && /everything/i.test(en[key]),
  );
  expect(about).toEqual([]);
});
