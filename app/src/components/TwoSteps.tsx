import { useEffect, useId, useRef, useState, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { t } from '@/i18n/t';
import { focusInPlace } from '@/lib/focusInPlace';

import { QuietButton } from './QuietButton';
import { bodyLineHeight, controlHeight, spacing } from './tokens';
import { Body, Button } from './ui';

type Action<Name extends string> = {
  name: Name;
  /** The first step, which does nothing but ask again. */
  first: string;
  /** What goes back, and names what is kept. */
  keep: string;
  /** The second step, which names the cost. */
  confirm: string;
  /** What the group is called while this is asked. */
  question: string;
  onConfirm: () => void;
};

type TwoStepsProps<Name extends string> = {
  /** What the group is called while nothing is asked. */
  label: string;
  actions: readonly Action<Name>[];
  armed: Name | null;
  onArm: (name: Name | null) => void;
  busy: boolean;
};

/**
 * Every action that takes two steps. One gesture must never make both, whatever moves on the page
 * meanwhile, so the button that acts is a `QuietButton`, which waits until the gesture is over.
 * Until something moves, it is not under the hand either: the button that goes back stands where
 * the first one was pressed, and the one that acts stands after all of them, in the place that is
 * kept for it from the start. Nothing can be pressed there before, and nothing below it moves.
 */
export function TwoSteps<Name extends string>(props: TwoStepsProps<Name>) {
  const { label, actions, armed, onArm, busy } = props;
  const group = useRef<ComponentRef<typeof View>>(null);
  const shown = useRef(armed);
  const asked = actions.find(({ name }) => name === armed);
  useEffect(() => {
    if (shown.current === armed) return;
    shown.current = armed;
    // The pressed button is gone, and the focus with it. It goes to the group and not to a button,
    // because a key that is still held down would press that.
    focusInPlace(group.current);
  }, [armed]);
  return (
    <View
      ref={group}
      role="group"
      aria-label={asked?.question ?? label}
      tabIndex={-1}
      style={styles.steps}
    >
      {actions.map(({ name, first, keep }) =>
        name === armed ? (
          <Button key={`keep ${name}`} disabled={busy} onPress={() => onArm(null)}>
            {keep}
          </Button>
        ) : (
          <Button key={name} disabled={busy} onPress={() => onArm(name)}>
            {first}
          </Button>
        ),
      )}
      {asked ? (
        <Confirm
          key={asked.name}
          disabled={busy}
          onConfirm={() => {
            asked.onConfirm();
            // It is disabled while it waits, which would drop the focus.
            focusInPlace(group.current);
          }}
        >
          {asked.confirm}
        </Confirm>
      ) : (
        <SecondStepRoom />
      )}
    </View>
  );
}

/** The place of a second step that is not asked yet. A label of two lines still fits its button. */
export function SecondStepRoom() {
  return <View style={styles.room} />;
}

type ConfirmProps = { children: string; disabled: boolean; onConfirm: () => void };

function Confirm({ children, disabled, onConfirm }: ConfirmProps) {
  const line = useId();
  const [isQuiet, setIsQuiet] = useState(false);
  return (
    <View style={styles.steps}>
      <QuietButton disabled={disabled} onPress={onConfirm} describedBy={line} onQuiet={setIsQuiet}>
        {children}
      </QuietButton>
      <View id={line} role="status">
        <Body>{t(isQuiet ? 'twoSteps.ready' : 'twoSteps.wait')}</Body>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  // The ring belongs to the buttons in it.
  steps: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
  room: { height: controlHeight + spacing.row + bodyLineHeight },
});
