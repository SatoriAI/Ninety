import type { components } from '@/api/schema';
import { t } from '@/i18n/t';

/** What undoing a change does and does not, from the words of the contract. */
export function describeUndo({
  routines,
  workout_id,
}: Pick<components['schemas']['Change'], 'routines' | 'workout_id'>): string[] {
  return [
    t('undo.program'),
    ...(routines.length > 0 ? [t('undo.routines'), t('undo.edits'), t('undo.notRestored')] : []),
    ...(workout_id !== null ? [t('undo.workout')] : []),
  ];
}
