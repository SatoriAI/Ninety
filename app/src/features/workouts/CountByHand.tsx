import { useQuery } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { useRef, useState, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { programQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { OneStepButton } from '@/components/OneStepButton';
import { spacing } from '@/components/tokens';
import { BulletList } from '@/components/ui';
import { useHevyWrite } from '@/features/changes/useHevyWrite';
import { Choice } from '@/features/preview/fields';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';
import { focusInPlace } from '@/lib/focusInPlace';

import type { AboutWorkout } from './aboutWorkout';
import { liftsToCount } from './describeWorkout';
import { counting } from './workoutActions';

type Schemas = components['schemas'];

const OUTCOMES: Schemas['CountRequest']['outcome'][] = ['complete', 'complete_missed'];

/** Counts a workout that moved nothing, as a proposal that always waits for the person. */
export function CountByHand({ workout, busy }: AboutWorkout) {
  const router = useRouter();
  const group = useRef<ComponentRef<typeof View>>(null);
  const lifts = liftsToCount(workout, useQuery(programQuery()).data);
  const only = lifts.length === 1 ? lifts[0]?.track : undefined;
  const [chosen, setChosen] = useState<string>();
  const [outcome, setOutcome] = useState<Schemas['CountRequest']['outcome']>('complete');
  const [isMissing, setIsMissing] = useState(false);
  const track = only ?? chosen;
  const { write, isPending, error } = useHevyWrite(
    counting(workout.id, { track: track ?? '', outcome }),
  );

  function submit() {
    if (track === undefined) return setIsMissing(true);
    focusInPlace(group.current);
    write(
      () => Promise.resolve(true),
      (id) => router.push({ pathname: '/proposals/[id]', params: { id } }),
    );
  }

  return (
    <View
      ref={group}
      role="group"
      aria-label={t('count.heading')}
      tabIndex={-1}
      style={styles.group}
    >
      <BulletList
        items={[t('count.does'), t('count.noSets'), t('count.missed'), t('count.waits')]}
      />
      <Choice
        label={t('count.lift')}
        options={lifts.map(({ track: value, name }) => ({ value, label: name }))}
        value={track ?? ''}
        onChange={(picked) => {
          setChosen(picked);
          setIsMissing(false);
        }}
        locked={busy}
        problems={isMissing ? [t('count.noLift')] : undefined}
      />
      <Choice
        label={t('count.outcome')}
        options={OUTCOMES.map((value) => ({ value, label: slugName('countOutcome', value) }))}
        value={outcome}
        onChange={setOutcome}
        locked={busy}
      />
      <OneStepButton
        disabled={busy}
        onPress={submit}
        ignored={t('judging.ignored')}
        says={isPending ? t('count.pending') : error ? t('judging.failed') : null}
      >
        {t('count.act')}
      </OneStepButton>
    </View>
  );
}

const styles = StyleSheet.create({
  // The ring belongs to the controls in it.
  group: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
});
