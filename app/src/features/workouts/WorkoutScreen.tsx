import { useQuery } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';
import { View } from 'react-native';

import {
  changeQuery,
  keys,
  programQuery,
  proposalQuery,
  settingsQuery,
  workoutQuery,
} from '@/api/queries';
import type { components } from '@/api/schema';
import { useLastError } from '@/api/useLastingMutation';
import { FocusedHeading } from '@/components/FocusedHeading';
import { OneRecord } from '@/components/OneRecord';
import { Body, BulletList, Callout, Screen, TextLink } from '@/components/ui';
import { ChangeLink } from '@/features/changes/ChangeLink';
import { useHevyWrite } from '@/features/changes/useHevyWrite';
import { describeVerdict } from '@/features/proposals/describeEffect';
import { ProposalLink } from '@/features/proposals/ProposalLink';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';
import { isAnswered } from '@/lib/isAnswered';
import { useOnce } from '@/lib/useOnce';
import { useShowWhenNew } from '@/lib/useShowWhenNew';

import { describeState, nameWorkout } from './describeWorkout';
import { JudgingFailure } from './JudgingFailure';
import { PausedNote } from './PausedNote';
import { recalculating } from './workoutActions';
import { WorkoutActions } from './WorkoutActions';

type Workout = components['schemas']['Workout'];

export function WorkoutScreen() {
  const id = String(useLocalSearchParams().id);
  return (
    <Screen>
      <OneRecord
        record={useQuery(workoutQuery(id))}
        loading={t('workout.loading')}
        notFound={t('workout.notFound')}
        notFoundHint={t('workout.notFoundHint')}
      >
        {(workout) => <WorkoutView key={workout.id} workout={workout} />}
      </OneRecord>
      <TextLink href="/workouts">{t('workout.listLink')}</TextLink>
      <TextLink href="/">{t('workout.homeLink')}</TextLink>
    </Screen>
  );
}

function WorkoutView({ workout }: { workout: Workout }) {
  const { id, source, verdicts, proposal_id } = workout;
  const state = describeState(workout);
  const line = useShowWhenNew(state);
  const settings = useQuery(settingsQuery());
  const reads = [useQuery(workoutQuery(id)), useQuery(programQuery()), settings];
  const proposal = useQuery({
    ...proposalQuery(proposal_id ?? ''),
    enabled: proposal_id !== null,
  });
  const change_id = proposal.data?.change_id ?? null;
  const change = useQuery({ ...changeQuery(change_id ?? ''), enabled: change_id !== null });
  // Whatever decides where an action stands is read first. After that nothing is put above one.
  const isReady = useOnce(
    reads.every(isAnswered) &&
      (proposal_id === null || isAnswered(proposal)) &&
      (change_id === null || isAnswered(change)),
  );
  const isUncertain = reads.some((read) => read.isFetching || read.isError || read.isPaused);
  return (
    <>
      <FocusedHeading>{t('workout.heading')}</FocusedHeading>
      <Body>{nameWorkout(workout)}</Body>
      <View ref={line} role="status" tabIndex={-1}>
        <Callout>{state}</Callout>
      </View>
      {verdicts.length > 0 && <BulletList items={verdicts.map(describeVerdict)} />}
      <Body>{t(source === 'demo' ? 'workout.noSetsDemo' : 'workout.noSets')}</Body>
      {isReady ? (
        <>
          <PausedNote isPaused={settings.data?.paused ?? false} />
          <WorkoutActions
            workout={workout}
            readAt={isUncertain ? null : Math.max(...reads.map((read) => read.dataUpdatedAt))}
          />
        </>
      ) : (
        <Body>{t('workout.actionsLoading')}</Body>
      )}
      <LastActions id={id} />
      {proposal.data && proposal_id !== null && <ProposalLink proposal={proposal.data} />}
      {proposal_id !== null && !proposal.data && (
        <TextLink href={{ pathname: '/proposals/[id]', params: { id: proposal_id } }}>
          {t('workout.proposalLink')}
        </TextLink>
      )}
      {change_id !== null && <ChangeLink id={change_id} label="workout.change" />}
    </>
  );
}

/** What came of the last request, below the actions so that it moves none of them. */
function LastActions({ id }: { id: string }) {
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
