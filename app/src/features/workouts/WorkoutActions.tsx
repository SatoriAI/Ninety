import { useIsMutating, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { View } from 'react-native';

import { keys, programQuery, settingsQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { useLastError } from '@/api/useLastingMutation';
import { Body, Button, SectionHeading } from '@/components/ui';
import { useHevyWrite } from '@/features/changes/useHevyWrite';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';
import { isAnswered } from '@/lib/isAnswered';
import { useOnce } from '@/lib/useOnce';

import { CountByHand } from './CountByHand';
import { liftsToCount } from './describeWorkout';
import { JudgingFailure } from './JudgingFailure';
import { Look, LookAnswer, type Rests } from './Look';
import { PausedNote } from './PausedNote';
import { Recalculate } from './Recalculate';
import { recalculating } from './workoutActions';

type Workout = components['schemas']['Workout'];

/** What the API opens for a workout, drawn once everything that decides its places was read. */
export function WorkoutActions({ workout }: { workout: Workout }) {
  const settings = useQuery(settingsQuery());
  const program = useQuery(programQuery());
  const isReady = useOnce([settings, program].every(isAnswered));
  if (!isReady) return <Body>{t('workout.actionsLoading')}</Body>;
  const isPaused = settings.data?.paused ?? false;
  return (
    <>
      <Actions
        workout={workout}
        isPaused={isPaused}
        // Of the settings, judging asks only whether Ninety is paused.
        rests={[workout, program.data, settings.data?.paused].map((part) => JSON.stringify(part))}
      />
      <LastActions workout={workout} />
    </>
  );
}

type ActionsProps = {
  workout: Workout;
  isPaused: boolean;
  rests: Rests;
};

/**
 * The actions as they stood when they were drawn. What is read again and differs could put one
 * where another was, so they go then until somebody asks for the new ones.
 */
function Actions({ workout, isPaused, rests }: ActionsProps) {
  const now = JSON.stringify(workout);
  const [stands, setStands] = useState(workout);
  const busy = useIsMutating({ mutationKey: keys.judging(workout.id) }) > 0;
  const hasAny = workout.can_recalculate || workout.can_count;
  // Decided anew whenever the actions are drawn.
  const note = <PausedNote key={JSON.stringify(stands)} isPaused={isPaused} />;
  if (JSON.stringify(stands) !== now) {
    // Where nothing is left to do, a workout that changed says so itself, above.
    if (!hasAny && isAnother(stands, workout))
      return <LookAnswer workout={workout} rests={rests} />;
    return (
      <>
        {note}
        <Body>{t(whatDiffers(stands, workout, isPaused))}</Body>
        {hasAny && <Button onPress={() => setStands(workout)}>{t('workout.showActions')}</Button>}
        <LookAnswer workout={workout} rests={rests} />
      </>
    );
  }
  return (
    <>
      {note}
      {workout.can_recalculate && (
        <>
          <SectionHeading>{t('recalculate.heading')}</SectionHeading>
          <Recalculate workout={workout} busy={busy} />
        </>
      )}
      <CountAndLook workout={workout} busy={busy} rests={rests} />
    </>
  );
}

type CountAndLookProps = { workout: Workout; busy: boolean; rests: Rests };

/** The look is below the form, so it waits with it: a form that came later would push it away. */
function CountAndLook({ workout, busy, rests }: CountAndLookProps) {
  const program = useQuery(programQuery());
  const failure = useLastError(keys.recalculating(workout.id));
  const [isAsked, setIsAsked] = useState(false);
  const lifts = liftsToCount(workout, program.data);
  const canDraw = lifts.length > 0;
  // A failure has a button of its own, below, where the form would come.
  const isDrawn = useOnce(canDraw && (failure === null || isAsked));
  // Without a form to come there is nothing to wait for.
  if (workout.can_count && !isDrawn)
    return (
      <>
        <SectionHeading>{t('count.heading')}</SectionHeading>
        <Body>{t(canDraw ? 'count.read' : 'count.unread')}</Body>
        <Button
          disabled={program.isFetching}
          onPress={() => (canDraw ? setIsAsked(true) : void program.refetch())}
        >
          {t(canDraw ? 'count.show' : 'count.readAgain')}
        </Button>
        <LookAnswer workout={workout} rests={rests} />
      </>
    );
  return (
    <>
      {workout.can_count && (
        <>
          <SectionHeading>{t('count.heading')}</SectionHeading>
          <CountByHand workout={workout} lifts={lifts} busy={busy} />
        </>
      )}
      {workout.can_recalculate && (
        <>
          <SectionHeading>{t('dryRun.heading')}</SectionHeading>
          <Look workout={workout} busy={busy} rests={rests} />
        </>
      )}
      <LookAnswer workout={workout} rests={rests} />
    </>
  );
}

/** What came of the last request, below the actions so that it moves none of them. */
function LastActions({ workout: { id } }: { workout: Workout }) {
  const { madeAt, error } = useHevyWrite(recalculating(id));
  const notCounted = useLastError(keys.counting(id));
  return (
    <>
      <View role="status">
        {madeAt !== null && (
          <Body>
            {t('workout.judgedAgain', {
              when: formatMoment(new Date(madeAt).toISOString(), LOCALE),
            })}
          </Body>
        )}
      </View>
      {error && <JudgingFailure error={error} lost={t('workout.lost')} />}
      {notCounted && <JudgingFailure error={notCounted} lost={t('workout.lost')} />}
    </>
  );
}

/** Whether the workout itself differs, and not only what can be done with it. */
function isAnother(before: Workout, now: Workout): boolean {
  const { can_count, can_recalculate } = now;
  return JSON.stringify({ ...before, can_count, can_recalculate }) !== JSON.stringify(now);
}

function whatDiffers(before: Workout, now: Workout, isPaused: boolean) {
  if (isAnother(before, now)) return 'workout.differs';
  if (isPaused && before.can_recalculate && !now.can_recalculate) return 'workout.pausedNow';
  return 'workout.actionsDiffer';
}
