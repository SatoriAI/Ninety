import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { StyleSheet, View, type GestureResponderEvent } from 'react-native';

import { Button } from './ui';

/**
 * How long the button takes no press by pointer or touch, counted from the last press elsewhere.
 * The slowest double click a system can be set to is 900 ms.
 */
const QUIET_MS = 1_000;

type QuietButtonProps = {
  children: string;
  disabled: boolean;
  onPress: () => void;
  /**
   * `first`: the wait is over once and for all, for a button that has just appeared. `every`: each
   * press elsewhere starts it anew, for a button that was there all along.
   */
  waitsFor: 'first' | 'every';
  /** What says that it waits, in words. */
  describedBy?: string;
  onQuiet?: (isQuiet: boolean) => void;
};

/**
 * A button that the rest of a gesture made elsewhere cannot press, whatever moves on the page
 * meanwhile. It acts only on a press that began on it when it was quiet.
 */
export function QuietButton(props: QuietButtonProps) {
  const { children, disabled, onPress, waitsFor, describedBy, onQuiet } = props;
  const self = useRef<ComponentRef<typeof View>>(null);
  const hasBegun = useRef(false);
  const [isQuiet, setIsQuiet] = useState(false);
  const watch = useRef<Watch>(null);
  useEffect(() => {
    function tell(quiet: boolean) {
      setIsQuiet(quiet);
      onQuiet?.(quiet);
    }
    const started = watchPresses(self.current, waitsFor, tell);
    watch.current = started;
    return started.stop;
  }, [waitsFor, onQuiet]);

  function press(event: GestureResponderEvent) {
    if (!hasBegun.current && isFromPointer(event)) return;
    hasBegun.current = false;
    // The rest of this gesture must not press it once more when the answer is quick.
    watch.current?.startAgain();
    onPress();
  }

  return (
    <View ref={self} role="group" aria-disabled={!isQuiet} style={!isQuiet && styles.waiting}>
      <Button
        disabled={disabled}
        onPress={press}
        onPressIn={() => (hasBegun.current = isQuiet)}
        describedBy={describedBy}
      >
        {children}
      </Button>
    </View>
  );
}

type Watch = { startAgain: () => void; stop: () => void };

/** Tells when the presses have stopped, and when the wait starts anew. */
function watchPresses(
  self: object | null,
  waitsFor: 'first' | 'every',
  tell: (isQuiet: boolean) => void,
): Watch {
  let isQuiet = false;
  let timer = setTimeout(end, QUIET_MS);
  function end() {
    isQuiet = true;
    tell(true);
  }
  function startAgain() {
    clearTimeout(timer);
    timer = setTimeout(end, QUIET_MS);
    if (isQuiet) tell(false);
    isQuiet = false;
  }
  const stopListening = onPointerDown((target) => {
    // A press on the button itself is what it waits for.
    if (isQuiet && (waitsFor === 'first' || isInside(self, target))) return;
    startAgain();
  });
  function stop() {
    clearTimeout(timer);
    stopListening();
  }
  return { startAgain, stop };
}

/** A phone has no document; there the wait is counted from the moment the button appeared. */
function onPointerDown(listener: (target: EventTarget | null) => void): () => void {
  if (typeof document === 'undefined') return () => {};
  const hear = ({ target }: Event) => listener(target);
  document.addEventListener('pointerdown', hear, true);
  return () => document.removeEventListener('pointerdown', hear, true);
}

function isInside(self: object | null, target: EventTarget | null): boolean {
  return self instanceof Node && target instanceof Node && self.contains(target);
}

/**
 * The browser counts the clicks of a pointer. It counts none for a key, a screen reader or a voice
 * command, and those need no wait: no gesture of a hand can come this way. A native press has no
 * count and waits like a pointer.
 */
function isFromPointer({ nativeEvent }: GestureResponderEvent): boolean {
  return !('detail' in nativeEvent) || nativeEvent.detail !== 0;
}

const styles = StyleSheet.create({ waiting: { opacity: 0.5 } });
