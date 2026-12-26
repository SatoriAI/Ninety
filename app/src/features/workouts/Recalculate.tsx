import { useState } from 'react';

import { Body } from '@/components/ui';
import { useHevyWrite } from '@/features/changes/useHevyWrite';
import { t } from '@/i18n/t';

import type { AboutWorkout } from './aboutWorkout';
import { JudgingAction } from './JudgingAction';
import { failureLine } from './JudgingFailure';
import { recalculating } from './workoutActions';

/** Judging a workout again. */
export function Recalculate({ workout: { id, status }, busy }: AboutWorkout) {
  const { write, isPending, answeredAt, error } = useHevyWrite(recalculating(id));
  const [drawnAt] = useState(() => Date.now());
  // An answer that changes the workout takes this away. So one that came since has changed nothing.
  const isSame = answeredAt !== null && answeredAt >= drawnAt;
  return (
    <>
      <Body>{t('recalculate.does')}</Body>
      <JudgingAction
        name="recalculate"
        waits={status === 'rejected' || status === 'undone'}
        busy={busy}
        pending={isPending ? t('recalculate.pending') : null}
        says={error ? failureLine(error) : isSame ? t('recalculate.same') : null}
        onAct={(check) => write(check)}
      />
    </>
  );
}
