import type { MessageKey } from '@/i18n/t';

/** The most characters the API reads in a weight. */
export const MOST_CHARACTERS = 80;

type Read = { value: string } | { problem: MessageKey };

/** What was typed as the contract writes a weight. It stays text: no digit is added or dropped. */
export function readWeight(typed: string): Read {
  return read(typed, /^[0-9]+([.,][0-9]+)?$/, 'preview.notAWeight', 'preview.noWeight');
}

export function readReps(typed: string): Read {
  return read(typed, /^[0-9]+$/, 'preview.notReps', 'preview.noReps');
}

function read(typed: string, shape: RegExp, wrong: MessageKey, missing: MessageKey): Read {
  const text = typed.trim();
  if (text === '') return { problem: missing };
  if (text.length > MOST_CHARACTERS) return { problem: 'preview.tooLong' };
  return shape.test(text) ? { value: text.replace(',', '.') } : { problem: wrong };
}
