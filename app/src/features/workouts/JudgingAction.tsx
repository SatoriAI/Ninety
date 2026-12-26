import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { OneStepButton } from '@/components/OneStepButton';
import { StatusLine } from '@/components/StatusLine';
import { spacing } from '@/components/tokens';
import { SecondStepRoom, TwoSteps } from '@/components/TwoSteps';
import { Body } from '@/components/ui';
import { t } from '@/i18n/t';
import { focusInPlace, rescueFocus } from '@/lib/focusInPlace';
import { useOnce } from '@/lib/useOnce';

import { useAutomatic, type Automatic } from './useAutomatic';
import { isStillAsked } from './workoutActions';

type JudgingActionProps = {
  name: 'recalculate' | 'simulate' | 'newWorkouts';
  /** Whether the proposal waits for the person whatever the settings say. */
  waits?: boolean;
  busy: boolean;
  /** What is said while it is judged, in one line. */
  pending: string | null;
  /** What came of it, in one line. */
  says: string | null;
  /** What has to hold right before it is sent. */
  onAct: (check: () => Promise<boolean>) => void;
};

/**
 * Has a workout judged. In automatic mode what comes of it can be written into Hevy at once, which
 * is said first and takes two steps. Drawn once the settings were read: from then on they change
 * one line of text and one step into two, and nothing here changes its place or its height.
 */
export function JudgingAction(props: JudgingActionProps) {
  const { name, waits = false, busy, pending, says, onAct } = props;
  const client = useQueryClient();
  const group = useRef<ComponentRef<typeof View>>(null);
  const [armed, setArmed] = useState<'act' | null>(null);
  const automatic = useAutomatic();
  const [opened] = useState(automatic);
  // Never back to one step: that would take away a second step that is asked already.
  const takesTwo = useOnce(!waits && automatic !== 'off');
  useEffect(() => {
    if (takesTwo) rescueFocus(group.current);
  }, [takesTwo]);
  return (
    <View
      ref={group}
      role="group"
      aria-label={t(`${name}.heading`)}
      tabIndex={-1}
      style={styles.group}
    >
      {waits ? (
        <Body>{t('judging.turnedDown')}</Body>
      ) : (
        <>
          <Body>{t(name === 'newWorkouts' ? 'newWorkouts.means' : 'judging.means')}</Body>
          <Body>{t(modeLine(automatic, opened))}</Body>
        </>
      )}
      {takesTwo ? (
        <>
          <TwoSteps
            label={t(`${name}.act`)}
            actions={[
              {
                name: 'act',
                first: t(`${name}.act`),
                keep: t(`${name}.keep`),
                confirm: t(`${name}.confirm`),
                question: t(`${name}.step`),
                onConfirm: () => onAct(() => Promise.resolve(true)),
              },
            ]}
            armed={armed}
            onArm={setArmed}
            busy={busy}
          />
          {/* Writing into Hevy as well is what takes long. */}
          <StatusLine>{(pending && t('judging.long')) ?? says ?? undefined}</StatusLine>
        </>
      ) : (
        <>
          <OneStepButton
            disabled={busy}
            onPress={() => {
              // It is disabled while it waits, which would drop the focus.
              focusInPlace(group.current);
              onAct(waits ? () => Promise.resolve(true) : () => isStillAsked(client));
            }}
            ignored={t('judging.ignored')}
            says={pending ?? says}
          >
            {t(`${name}.act`)}
          </OneStepButton>
          {/* One step can become two, which moves nothing below it. */}
          <SecondStepRoom />
        </>
      )}
    </View>
  );
}

/** Each fits one line of the smallest screen, so that a change moves nothing. */
function modeLine(now: Automatic, opened: Automatic) {
  if (now === 'on' && opened === 'off') return 'judging.turnedOn';
  return `judging.${now}` as const;
}

const styles = StyleSheet.create({
  // The ring belongs to the button in it.
  group: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
});
