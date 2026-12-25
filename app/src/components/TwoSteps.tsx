import { useEffect, useId, useRef, useState, type ComponentRef } from 'react';
import { StyleSheet, View, type GestureResponderEvent } from 'react-native';

import { t } from '@/i18n/t';
import { focusInPlace } from '@/lib/focusInPlace';

import { spacing } from './tokens';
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
 * How long the button that acts takes no press by pointer or touch, counted from the last press of
 * the gesture that made it appear. The slowest double click a system can be set to is 900 ms.
 */
const QUIET_MS = 1_000;

/**
 * Every action that takes two steps. One gesture must never make both, whatever moves on the page
 * meanwhile, so the button that acts waits until the gesture is over. Until something moves, it is
 * not under the hand either: the button that goes back stands where the first one was pressed, and
 * the one that acts stands after all of them, where no button was.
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
      {asked && (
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
      )}
    </View>
  );
}

type ConfirmProps = { children: string; disabled: boolean; onConfirm: () => void };

/** Acts only on a press that began on it, and by pointer or touch only once the gesture is over. */
function Confirm({ children, disabled, onConfirm }: ConfirmProps) {
  const line = useId();
  const hasBegun = useRef(false);
  const { isOver, startAgain } = useGestureEnd();

  function begin({ nativeEvent }: GestureResponderEvent) {
    // The focus was not here when the step appeared, so no held key can come this way.
    hasBegun.current = isOver || 'key' in nativeEvent;
  }

  function press(event: GestureResponderEvent) {
    if (!hasBegun.current && isFromPointerOrKey(event)) return;
    hasBegun.current = false;
    // The rest of this gesture must not send it once more when the answer is quick.
    startAgain();
    onConfirm();
  }

  return (
    <View role="group" aria-disabled={!isOver} style={[styles.steps, !isOver && styles.waiting]}>
      <Button disabled={disabled} onPress={press} onPressIn={begin} describedBy={line}>
        {children}
      </Button>
      <View id={line} role="status">
        <Body>{t(isOver ? 'twoSteps.ready' : 'twoSteps.wait')}</Body>
      </View>
    </View>
  );
}

/** Whether no press has been made for a while. One made earlier, anywhere, starts the wait anew. */
function useGestureEnd() {
  const [isOver, setIsOver] = useState(false);
  const stop = useRef(() => {});
  useEffect(() => {
    stop.current = watchGesture(() => setIsOver(true));
    return () => stop.current();
  }, []);
  function startAgain() {
    stop.current();
    setIsOver(false);
    stop.current = watchGesture(() => setIsOver(true));
  }
  return { isOver, startAgain };
}

/** Calls `onEnd` once the presses have stopped. Returns what gives up on it. */
function watchGesture(onEnd: () => void): () => void {
  let timer = setTimeout(end, QUIET_MS);
  function end() {
    stopListening();
    onEnd();
  }
  const stopListening = onPointerDown(() => {
    clearTimeout(timer);
    timer = setTimeout(end, QUIET_MS);
  });
  return () => {
    clearTimeout(timer);
    stopListening();
  };
}

/** A phone has no document; there the wait is counted from the moment the step appeared. */
function onPointerDown(listener: () => void): () => void {
  if (typeof document === 'undefined') return () => {};
  document.addEventListener('pointerdown', listener, true);
  return () => document.removeEventListener('pointerdown', listener, true);
}

/** A screen reader or a voice command clicks without either, and then the browser counts no click. */
function isFromPointerOrKey({ nativeEvent }: GestureResponderEvent): boolean {
  return 'key' in nativeEvent || ('detail' in nativeEvent && nativeEvent.detail !== 0);
}

const styles = StyleSheet.create({
  // The ring belongs to the buttons in it.
  steps: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
  waiting: { opacity: 0.5 },
});
