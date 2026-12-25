import { useRef, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { api } from '@/api/client';
import { errText } from '@/api/errors';
import { keys } from '@/api/queries';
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

type LookProps = AboutWorkout & {
  /** When what a look rests on was last read; null while it is being read, or cannot be. */
  readAt: number | null;
};

/**
 * What judging the workout would do. It stands last, because its answer is long. The answer goes
 * with the next read of anything it rests on: it is about that moment and no other.
 */
export function Look({ workout: { id }, busy, readAt }: LookProps) {
  const group = useRef<ComponentRef<typeof View>>(null);
  const { send, last, isPending, error } = useLastingMutation({
    mutationKey: keys.dryRunning(id),
    apartFrom: keys.judging(id),
    mutationFn: async () => {
      const at = Date.now();
      const body = { workout_id: id };
      return { at, run: await unwrap(api.POST('/api/v1/dry-runs', { body })) };
    },
  });
  const seen = last?.data && readAt !== null && last.data.at >= readAt ? last.data : null;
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
          send(undefined);
        }}
        ignored={t('judging.ignored')}
        says={isPending ? t('dryRun.pending') : null}
      >
        {t('dryRun.act')}
      </OneStepButton>
      {error && <ErrorNote>{errText(error, t)}</ErrorNote>}
      <View role="status">
        {seen && (
          <Callout>
            {t(seen.run.held === null ? 'dryRun.moves' : 'dryRun.holds', {
              when: formatMoment(new Date(seen.at).toISOString(), LOCALE),
              reason: slugName('held', seen.run.held ?? ''),
            })}
          </Callout>
        )}
      </View>
      {seen && <EffectView effect={seen.run.effect} judged />}
    </View>
  );
}

const styles = StyleSheet.create({
  // The ring belongs to the controls in it.
  group: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
});
