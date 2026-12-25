import { useIsMutating } from '@tanstack/react-query';
import { useState } from 'react';

import { keys } from '@/api/queries';
import type { components } from '@/api/schema';
import { Body, Button, SectionHeading } from '@/components/ui';
import { t } from '@/i18n/t';

import { CountByHand } from './CountByHand';
import { Look } from './Look';
import { Recalculate } from './Recalculate';

type WorkoutActionsProps = {
  workout: components['schemas']['Workout'];
  /** When what a look rests on was last read; null while it is being read, or cannot be. */
  readAt: number | null;
};

/**
 * What the API opens for a workout, as it stood when this was drawn. A workout that is read again
 * and differs could put one action where another was, so the actions then go until somebody asks
 * for the new ones.
 */
export function WorkoutActions({ workout, readAt }: WorkoutActionsProps) {
  const now = JSON.stringify(workout);
  const [stands, setStands] = useState(now);
  const busy = useIsMutating({ mutationKey: keys.judging(workout.id) }) > 0;
  const { can_recalculate, can_count } = workout;
  if (!can_recalculate && !can_count) return null;
  if (stands !== now)
    return (
      <>
        <Body>{t('workout.differs')}</Body>
        <Button onPress={() => setStands(now)}>{t('workout.showActions')}</Button>
      </>
    );
  return (
    <>
      {can_recalculate && (
        <>
          <SectionHeading>{t('recalculate.heading')}</SectionHeading>
          <Recalculate workout={workout} busy={busy} />
        </>
      )}
      {can_count && (
        <>
          <SectionHeading>{t('count.heading')}</SectionHeading>
          <CountByHand workout={workout} busy={busy} />
        </>
      )}
      {can_recalculate && (
        <>
          <SectionHeading>{t('dryRun.heading')}</SectionHeading>
          <Look workout={workout} busy={busy} readAt={readAt} />
        </>
      )}
    </>
  );
}
