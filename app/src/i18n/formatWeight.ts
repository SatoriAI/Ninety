import type { components } from '@/api/schema';

import { t } from './t';

/** A weight exactly as the API wrote it: the amount stays a string and is never read as a number. */
export function formatWeight({ amount, unit }: components['schemas']['Weight']): string {
  return t('weight', { amount, unit });
}
