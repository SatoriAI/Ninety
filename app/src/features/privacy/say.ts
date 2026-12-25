import { t, type MessageKey } from '@/i18n/t';

import { RETENTION } from './retention';

const NUMBERS = Object.fromEntries(
  Object.entries(RETENTION).map(([name, number]) => [name, String(number)]),
);

/** A sentence of the privacy page, with the numbers it names. */
export function say(key: MessageKey): string {
  return t(key, NUMBERS);
}
