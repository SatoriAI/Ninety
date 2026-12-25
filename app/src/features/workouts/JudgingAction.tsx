import { useQueryClient } from '@tanstack/react-query';
import { useRef, useState, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { spacing } from '@/components/tokens';
import { TwoSteps } from '@/components/TwoSteps';
import { Body, Button } from '@/components/ui';
import { t } from '@/i18n/t';
import { focusInPlace } from '@/lib/focusInPlace';

import { useAutomatic } from './useAutomatic';
import { isStillAsked } from './workoutActions';

type JudgingActionProps = {
  name: 'recalculate' | 'simulate';
  /** Whether the proposal waits for the person whatever the settings say. */
  waits?: boolean;
  busy: boolean;
  /** What has to hold right before it is sent. */
  onAct: (check: () => Promise<boolean>) => void;
};

/**
 * Has a workout judged. In automatic mode what comes of it can be written into Hevy at once, which
 * is said first and takes two steps.
 */
export function JudgingAction({ name, waits = false, busy, onAct }: JudgingActionProps) {
  const client = useQueryClient();
  const group = useRef<ComponentRef<typeof View>>(null);
  const [armed, setArmed] = useState<'act' | null>(null);
  const automatic = useAutomatic();
  // The button would move under the hand when the sentence above it changes.
  if (!waits && automatic === 'loading') return <Body>{t('settings.loading')}</Body>;
  if (waits || automatic === 'off')
    return (
      <View
        ref={group}
        role="group"
        aria-label={t(`${name}.act`)}
        tabIndex={-1}
        style={styles.group}
      >
        <Body>{t(waits ? 'judging.turnedDown' : 'judging.asks')}</Body>
        <Button
          disabled={busy}
          onPress={() => {
            // It is disabled while it waits, which would drop the focus.
            focusInPlace(group.current);
            onAct(waits ? () => Promise.resolve(true) : () => isStillAsked(client));
          }}
        >
          {t(`${name}.act`)}
        </Button>
      </View>
    );
  return (
    <>
      <Body>{t(automatic === 'on' ? 'judging.automatic' : 'judging.unknown')}</Body>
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
    </>
  );
}

const styles = StyleSheet.create({
  // The ring belongs to the button in it.
  group: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
});
