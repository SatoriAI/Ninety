import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { errText } from '@/api/errors';
import { LostAnswerError } from '@/api/lostAnswer';
import { OneStepButton } from '@/components/OneStepButton';
import { spacing } from '@/components/tokens';
import { TwoSteps } from '@/components/TwoSteps';
import { Body, BulletList, ErrorNote } from '@/components/ui';
import { t } from '@/i18n/t';
import { focusInPlace } from '@/lib/focusInPlace';

import { useChangeSetting, type Switch } from './useChangeSetting';

type SwitchControlProps = {
  name: Switch;
  on: boolean;
  /** What it does, said before it can be turned on. */
  says: string[];
};

/** One switch. What lets somebody else write into Hevy takes two steps to turn on. */
export function SwitchControl({ name, on, says }: SwitchControlProps) {
  const section = useRef<ComponentRef<typeof View>>(null);
  const hasAsked = useRef(false);
  const shown = useRef(on);
  const { send, last, isPending, error } = useChangeSetting();
  const isAbout = last?.variables?.name === name;
  useEffect(() => {
    if (shown.current === on) return;
    shown.current = on;
    // The button that was pressed is gone, and the focus with it.
    if (hasAsked.current) focusInPlace(section.current);
    hasAsked.current = false;
  }, [on]);

  function turn() {
    hasAsked.current = true;
    send({ name, on: !on });
  }

  return (
    <View
      ref={section}
      role="group"
      aria-label={t(`${name}.heading`)}
      tabIndex={-1}
      style={styles.section}
    >
      <View role="status">
        <Body>{t(on ? `${name}.on` : `${name}.off`)}</Body>
      </View>
      <BulletList items={says} />
      {on || name === 'paused' ? (
        // A new button for each state: the second half of a double press must not turn it back.
        <OneStepButton
          key={String(on)}
          disabled={isPending}
          onPress={() => {
            focusInPlace(section.current);
            turn();
          }}
          ignored={t('settings.ignored')}
        >
          {t(on ? `${name}.turnOff` : `${name}.turnOn`)}
        </OneStepButton>
      ) : (
        <TurnOn name={name} busy={isPending} onConfirm={turn} />
      )}
      <View role="status">{isAbout && isPending && <Body>{t('settings.saving')}</Body>}</View>
      {isAbout && error && <ErrorNote>{failureOf(error)}</ErrorNote>}
    </View>
  );
}

type TurnOnProps = {
  name: Exclude<Switch, 'paused'>;
  busy: boolean;
  onConfirm: () => void;
};

function TurnOn({ name, busy, onConfirm }: TurnOnProps) {
  const [armed, setArmed] = useState<'on' | null>(null);
  return (
    <TwoSteps
      label={t(`${name}.turnOn`)}
      actions={[
        {
          name: 'on',
          first: t(`${name}.turnOn`),
          keep: t(`${name}.keep`),
          confirm: t(`${name}.confirm`),
          question: t(`${name}.step`),
          onConfirm,
        },
      ]}
      armed={armed}
      onArm={setArmed}
      busy={busy}
    />
  );
}

function failureOf(error: Error): string {
  if (error instanceof LostAnswerError)
    return t(error.readAgain ? 'settings.lost' : 'settings.lostUnread');
  return t('settings.notChanged', { reason: errText(error, t) });
}

const styles = StyleSheet.create({
  // The ring belongs to the controls in it.
  section: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
});
