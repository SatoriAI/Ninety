import { useQuery } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { ApiError } from '@/api/errors';
import { proposalQuery, workoutQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { FocusedHeading } from '@/components/FocusedHeading';
import { OneRecord } from '@/components/OneRecord';
import { controlHeight } from '@/components/tokens';
import { Body, BulletList, Callout, Heading, Screen, TextLink } from '@/components/ui';
import { describeVerdict } from '@/features/proposals/describeEffect';
import { t } from '@/i18n/t';
import { useShowWhenNew } from '@/lib/useShowWhenNew';

import { describeState, nameWorkout } from './describeWorkout';
import { WorkoutActions } from './WorkoutActions';

type Workout = components['schemas']['Workout'];

/**
 * Nothing that can be pressed ever stands where an action comes later: the links are above the
 * actions from the start, and whatever could change the height of what is above them is reserved.
 */
export function WorkoutScreen() {
  const id = String(useLocalSearchParams().id);
  const record = useQuery(workoutQuery(id));
  const isMissing = record.error instanceof ApiError && record.error.status === 404;
  return (
    <Screen>
      {record.data === undefined && !isMissing && (
        <>
          <Heading>{t('workout.heading')}</Heading>
          <WaysOut />
        </>
      )}
      <OneRecord
        record={record}
        loading={t('workout.loading')}
        notFound={t('workout.notFound')}
        notFoundHint={t('workout.notFoundHint')}
      >
        {(workout) => <WorkoutView key={workout.id} workout={workout} />}
      </OneRecord>
      {record.data === undefined && isMissing && <WaysOut />}
    </Screen>
  );
}

function WaysOut() {
  return (
    <>
      <TextLink href="/workouts">{t('workout.listLink')}</TextLink>
      <TextLink href="/">{t('workout.homeLink')}</TextLink>
    </>
  );
}

function WorkoutView({ workout }: { workout: Workout }) {
  const { source, verdicts, proposal_id } = workout;
  const state = describeState(workout);
  const line = useShowWhenNew(state);
  return (
    <>
      <FocusedHeading>{t('workout.heading')}</FocusedHeading>
      <WaysOut />
      <Body>{nameWorkout(workout)}</Body>
      <View ref={line} role="status" tabIndex={-1}>
        <Callout>{state}</Callout>
      </View>
      {proposal_id !== null && <Outcome proposalId={proposal_id} />}
      {verdicts.length > 0 && <BulletList items={verdicts.map(describeVerdict)} />}
      <Body>{t(source === 'demo' ? 'workout.noSetsDemo' : 'workout.noSets')}</Body>
      <WorkoutActions workout={workout} />
    </>
  );
}

/** The proposal a workout led to and, once that is known, the change. Its place is kept. */
function Outcome({ proposalId }: { proposalId: string }) {
  const changeId = useQuery(proposalQuery(proposalId)).data?.change_id;
  return (
    <>
      <TextLink href={{ pathname: '/proposals/[id]', params: { id: proposalId } }}>
        {t('workout.proposalLink')}
      </TextLink>
      <View style={styles.link}>
        {changeId && (
          <TextLink href={{ pathname: '/changes/[id]', params: { id: changeId } }}>
            {t('workout.changeLink')}
          </TextLink>
        )}
      </View>
    </>
  );
}

const styles = StyleSheet.create({ link: { minHeight: controlHeight } });
