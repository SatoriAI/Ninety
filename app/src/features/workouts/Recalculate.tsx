import { Body } from '@/components/ui';
import { useHevyWrite } from '@/features/changes/useHevyWrite';
import { t } from '@/i18n/t';

import type { AboutWorkout } from './aboutWorkout';
import { JudgingAction } from './JudgingAction';
import { recalculating } from './workoutActions';

/** Judging a workout again. */
export function Recalculate({ workout, busy }: AboutWorkout) {
  const { id, status } = workout;
  const { write, isPending, isAnswered, error } = useHevyWrite(recalculating(id));
  return (
    <>
      <Body>{t('recalculate.does')}</Body>
      {/* An undone one is judged by when its lift was opened before the change. */}
      {status !== 'undone' && <Body>{t('recalculate.stale')}</Body>}
      <JudgingAction
        name="recalculate"
        waits={status === 'rejected' || status === 'undone'}
        busy={busy}
        // While this stands the workout is what it was, so an answer has changed nothing.
        says={
          isPending
            ? t('recalculate.pending')
            : error
              ? t('judging.failed')
              : isAnswered
                ? t('recalculate.same')
                : null
        }
        onAct={(check) => write(check)}
      />
    </>
  );
}
