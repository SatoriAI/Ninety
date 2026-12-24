import type { MessageKey } from '@/i18n/t';

/** The most characters the API reads in a weight. */
export const MOST_CHARACTERS = 80;

/** Far from where a number type loses digits. How many reps a program allows is the API's to say. */
const MOST_REPS_DIGITS = 4;

type Read = { value: string } | { problem: MessageKey };

/** What was typed as the contract writes a weight. It stays text: no digit is added or dropped. */
export function readWeight(typed: string): Read {
  return read(
    typed,
    /^[0-9]+([.,][0-9]+)?$/,
    MOST_CHARACTERS,
    'preview.notAWeight',
    'preview.noWeight',
  );
}

export function readReps(typed: string): Read {
  return read(typed, /^[0-9]+$/, MOST_REPS_DIGITS, 'preview.notReps', 'preview.noReps');
}

function read(
  typed: string,
  shape: RegExp,
  most: number,
  wrong: MessageKey,
  missing: MessageKey,
): Read {
  const text = typed.trim();
  if (text === '') return { problem: missing };
  if (text.length > most) return { problem: 'preview.tooLong' };
  return shape.test(text) ? { value: text.replace(',', '.') } : { problem: wrong };
}
