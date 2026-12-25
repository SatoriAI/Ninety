import { useIsMutating, useQuery } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';
import { View } from 'react-native';

import { keys, proposalQuery, workoutQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { useLastError } from '@/api/useLastingMutation';
import { FocusedHeading } from '@/components/FocusedHeading';
import { OneRecord } from '@/components/OneRecord';
import { Body, BulletList, Callout, Screen, SectionHeading, TextLink } from '@/components/ui';
import { ChangeLink } from '@/features/changes/ChangeLink';
import { useHevyWrite } from '@/features/changes/useHevyWrite';
import { describeVerdict } from '@/features/proposals/describeEffect';
import { ProposalLink } from '@/features/proposals/ProposalLink';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';
import { useShowWhenNew } from '@/lib/useShowWhenNew';

import { CountByHand } from './CountByHand';
import { describeState, nameWorkout } from './describeWorkout';
import { JudgingFailure } from './JudgingFailure';
import { Recalculate } from './Recalculate';
import { recalculating } from './workoutActions';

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
  const { id, source, verdicts, proposal_id, can_count, can_recalculate } = workout;
  const state = describeState(workout);
  const busy = useIsMutating({ mutationKey: keys.judging(id) }) > 0;
  const line = useShowWhenNew(state);
  return (
    <>
      <FocusedHeading>{t('workout.heading')}</FocusedHeading>
      <Body>{nameWorkout(workout)}</Body>
      <View ref={line} role="status" tabIndex={-1}>
        <Callout>{state}</Callout>
      </View>
      <LastActions id={id} />
      {proposal_id && <Outcome proposalId={proposal_id} />}
      {verdicts.length > 0 && <BulletList items={verdicts.map(describeVerdict)} />}
      <Body>{t(source === 'demo' ? 'workout.noSetsDemo' : 'workout.noSets')}</Body>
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
    </>
  );
}

/** Stands apart from the actions, because an answer can take those away. */
function LastActions({ id }: { id: string }) {
  const recalculation = useHevyWrite(recalculating(id));
  const notCounted = useLastError(keys.counting(id));
  return (
    <>
      <View role="status">
        {recalculation.madeAt !== null && (
          <Body>
            {t('workout.judgedAgain', {
              when: formatMoment(new Date(recalculation.madeAt).toISOString(), LOCALE),
            })}
          </Body>
        )}
      </View>
      {recalculation.error && (
        <JudgingFailure error={recalculation.error} lost={t('workout.lost')} />
      )}
      {notCounted && <JudgingFailure error={notCounted} lost={t('workout.lost')} />}
    </>
  );
}

/** The proposal a workout led to and, once that is applied, the change. */
function Outcome({ proposalId }: { proposalId: string }) {
  const { data: proposal } = useQuery(proposalQuery(proposalId));
  if (!proposal)
    return (
      <TextLink href={{ pathname: '/proposals/[id]', params: { id: proposalId } }}>
        {t('workout.proposalLink')}
      </TextLink>
    );
  return (
    <>
      <ProposalLink proposal={proposal} />
      {proposal.change_id && <ChangeLink id={proposal.change_id} label="workout.change" />}
    </>
  );
}
