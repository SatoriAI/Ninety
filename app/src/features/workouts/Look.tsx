import { useRef, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { api } from '@/api/client';
import { errText } from '@/api/errors';
import { keys } from '@/api/queries';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';
import { useLastingMutation } from '@/api/useLastingMutation';
import { OneStepButton } from '@/components/OneStepButton';
import { spacing } from '@/components/tokens';
import { Body, Callout, ErrorNote } from '@/components/ui';
import { EffectView } from '@/features/proposals/EffectView';
import { slugName } from '@/i18n/slugName';
import { LOCALE, t } from '@/i18n/t';
import { focusInPlace } from '@/lib/focusInPlace';
import { formatMoment } from '@/lib/formatDate';

import type { AboutWorkout } from './aboutWorkout';

/** Everything a look rests on, as it was last read. What was never read is missing. */
export type Rests = readonly (string | undefined)[];

type WithRests = { rests: Rests };

function useLook(id: string) {
  return useLastingMutation({
    mutationKey: keys.dryRunning(id),
    apartFrom: keys.judging(id),
    mutationFn: async (rests: Rests) => {
      const at = Date.now();
      const body = { workout_id: id };
      return { at, rests, run: await unwrap(api.POST('/api/v1/dry-runs', { body })) };
    },
  });
}

/** Asks what judging the workout would do. */
export function Look({ workout: { id }, busy, rests }: AboutWorkout & WithRests) {
  const group = useRef<ComponentRef<typeof View>>(null);
  const { send, isPending } = useLook(id);
  return (
    <View
      ref={group}
      role="group"
      aria-label={t('dryRun.heading')}
      tabIndex={-1}
      style={styles.group}
    >
      <Body>{t('dryRun.does')}</Body>
      <OneStepButton
        disabled={busy}
        onPress={() => {
          focusInPlace(group.current);
          send(rests);
        }}
        ignored={t('judging.ignored')}
        says={isPending ? t('dryRun.pending') : null}
      >
        {t('dryRun.act')}
      </OneStepButton>
    </View>
  );
}

type LookAnswerProps = WithRests & { workout: components['schemas']['Workout'] };

/**
 * What a look said, which is about the moment it names. When anything it rests on was read since and
 * differs, it says that instead. Whoever asked is always answered, also when the button is gone.
 */
export function LookAnswer({ workout, rests }: LookAnswerProps) {
  const { last, isPending, error } = useLook(workout.id);
  const seen = isPending ? undefined : last?.data;
  const isOld = seen?.rests.some((part, at) => part && rests[at] && part !== rests[at]) ?? false;
  return (
    <>
      {error && <ErrorNote>{t('dryRun.failed', { reason: errText(error, t) })}</ErrorNote>}
      <View role="status">
        {isOld && (
          <Body>{t(workout.can_recalculate ? 'dryRun.changed' : 'dryRun.changedForGood')}</Body>
        )}
        {seen && !isOld && (
          <Callout>
            {t(seen.run.held === null ? 'dryRun.moves' : 'dryRun.holds', {
              when: formatMoment(new Date(seen.at).toISOString(), LOCALE),
              reason: slugName('held', seen.run.held ?? ''),
            })}
          </Callout>
        )}
      </View>
      {seen && !isOld && <EffectView effect={seen.run.effect} judged imagined />}
    </>
  );
}

const styles = StyleSheet.create({
  // The ring belongs to the control in it.
  group: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
});
