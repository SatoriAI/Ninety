import { useRef, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { api } from '@/api/client';
import { errText } from '@/api/errors';
import { keys } from '@/api/queries';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';
import { useLastingMutation } from '@/api/useLastingMutation';
import { spacing } from '@/components/tokens';
import { Body, Button, Callout, ErrorNote } from '@/components/ui';
import { useHevyWrite } from '@/features/changes/useHevyWrite';
import { EffectView } from '@/features/proposals/EffectView';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';
import { focusInPlace } from '@/lib/focusInPlace';

import { JudgingAction } from './JudgingAction';
import { recalculating } from './workoutActions';

type Schemas = components['schemas'];

type RecalculateProps = {
  workout: Schemas['Workout'];
  /** Whether anything about the workout is being asked. */
  busy: boolean;
};

/** Judging a workout again, and first looking at what that would do. */
export function Recalculate({ workout, busy }: RecalculateProps) {
  const { id, status } = workout;
  const { write, isPending, madeAt } = useHevyWrite(recalculating(id));
  return (
    <>
      <Body>{t('recalculate.does')}</Body>
      <JudgingAction
        name="recalculate"
        waits={status === 'rejected' || status === 'undone'}
        busy={busy}
        onAct={(check) => write(check)}
      />
      <View role="status">{isPending && <Body>{t('recalculate.pending')}</Body>}</View>
      <DryRun id={id} busy={busy} since={madeAt ?? 0} />
    </>
  );
}

type DryRunProps = {
  id: string;
  busy: boolean;
  /** When the workout was last judged. What was looked at before says nothing any more. */
  since: number;
};

function DryRun({ id, busy, since }: DryRunProps) {
  const group = useRef<ComponentRef<typeof View>>(null);
  const { send, last, isPending, error } = useLastingMutation({
    mutationKey: keys.dryRunning(id),
    mutationFn: async () => {
      const body = { workout_id: id };
      return { at: Date.now(), run: await unwrap(api.POST('/api/v1/dry-runs', { body })) };
    },
  });
  const run = last?.data && last.data.at > since ? last.data.run : null;
  return (
    <View ref={group} role="group" aria-label={t('dryRun.act')} tabIndex={-1} style={styles.group}>
      <Body>{t('dryRun.does')}</Body>
      <Button
        disabled={busy}
        onPress={() => {
          focusInPlace(group.current);
          send(undefined);
        }}
      >
        {t('dryRun.act')}
      </Button>
      <View role="status">
        {isPending && <Body>{t('dryRun.pending')}</Body>}
        {run && (
          <Callout>
            {run.held === null
              ? t('dryRun.moves')
              : t('dryRun.holds', { reason: slugName('held', run.held) })}
          </Callout>
        )}
      </View>
      {run && <EffectView effect={run.effect} judged />}
      {error && <ErrorNote>{errText(error, t)}</ErrorNote>}
    </View>
  );
}

const styles = StyleSheet.create({
  // The ring belongs to the controls in it.
  group: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
});
