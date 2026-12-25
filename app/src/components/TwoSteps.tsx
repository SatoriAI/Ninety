import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { StyleSheet, View, type GestureResponderEvent } from 'react-native';

import { spacing } from './tokens';
import { Button } from './ui';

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
 * Every action that takes two steps. One gesture must never make both, so the button that goes back
 * stands where the first one was pressed, and the one that acts stands after all of them, where no
 * button was.
 */
export function TwoSteps<Name extends string>(props: TwoStepsProps<Name>) {
  const { label, actions, armed, onArm, busy } = props;
  const group = useRef<ComponentRef<typeof View>>(null);
  const [opened] = useState(armed);
  const hasMoved = useRef(false);
  const asked = actions.find(({ name }) => name === armed);
  useEffect(() => {
    // The pressed button is gone, and the focus with it. It goes to the group and not to a button,
    // because a key that is still held down would press that.
    if (hasMoved.current || armed !== opened) group.current?.focus();
    hasMoved.current ||= armed !== opened;
  }, [armed, opened]);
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
      {asked && (
        <Confirm
          key={asked.name}
          disabled={busy}
          onConfirm={() => {
            asked.onConfirm();
            // It is disabled while it waits, which would drop the focus.
            group.current?.focus();
          }}
        >
          {asked.confirm}
        </Confirm>
      )}
    </View>
  );
}

type ConfirmProps = { children: string; disabled: boolean; onConfirm: () => void };

/** Acts only on a press that began on it, so on none that began before it was there. */
function Confirm({ children, disabled, onConfirm }: ConfirmProps) {
  const hasBegun = useRef(false);
  function press(event: GestureResponderEvent) {
    if (!hasBegun.current && isFromPointerOrKey(event)) return;
    hasBegun.current = false;
    onConfirm();
  }
  return (
    <Button disabled={disabled} onPress={press} onPressIn={() => (hasBegun.current = true)}>
      {children}
    </Button>
  );
}

/** A screen reader or a voice command clicks without either, and then the browser counts no click. */
function isFromPointerOrKey({ nativeEvent }: GestureResponderEvent): boolean {
  return 'key' in nativeEvent || ('detail' in nativeEvent && nativeEvent.detail !== 0);
}

const styles = StyleSheet.create({
  // The ring belongs to the buttons in it.
  steps: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
});
