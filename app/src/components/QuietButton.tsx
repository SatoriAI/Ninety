import { useEffect, useRef, useState } from 'react';
import { StyleSheet, View, type GestureResponderEvent } from 'react-native';

import { isFromPointer } from '@/lib/isFromPointer';

import { Button } from './ui';

/**
 * How long the button takes no press by pointer or touch, counted from the last press.
 * The slowest double click a system can be set to is 900 ms.
 */
const QUIET_MS = 1_000;

type QuietButtonProps = {
  children: string;
  disabled: boolean;
  onPress: () => void;
  /** What says that it waits, in words. */
  describedBy: string;
  onQuiet: (isQuiet: boolean) => void;
};

/**
 * For a button that has just appeared. The rest of the gesture that brought it cannot press it,
 * whatever moves on the page meanwhile: it acts only on a press that began on it when it was quiet.
 */
export function QuietButton(props: QuietButtonProps) {
  const { children, disabled, onPress, describedBy, onQuiet } = props;
  const hasBegun = useRef(false);
  const [isQuiet, setIsQuiet] = useState(false);
  const watch = useRef<Watch>(null);
  useEffect(() => {
    function tell(quiet: boolean) {
      setIsQuiet(quiet);
      onQuiet(quiet);
    }
    const started = watchPresses(tell);
    watch.current = started;
    return started.stop;
  }, [onQuiet]);

  function press(event: GestureResponderEvent) {
    if (!hasBegun.current && isFromPointer(event)) return;
    hasBegun.current = false;
    // The rest of this gesture must not press it once more when the answer is quick.
    watch.current?.startAgain();
    onPress();
  }

  return (
    <View role="group" aria-disabled={!isQuiet} style={!isQuiet && styles.waiting}>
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
function watchPresses(tell: (isQuiet: boolean) => void): Watch {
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
  const stopListening = onPointerDown(() => {
    if (!isQuiet) startAgain();
  });
  function stop() {
    clearTimeout(timer);
    stopListening();
  }
  return { startAgain, stop };
}

/** A phone has no document; there the wait is counted from the moment the button appeared. */
function onPointerDown(listener: () => void): () => void {
  if (typeof document === 'undefined') return () => {};
  document.addEventListener('pointerdown', listener, true);
  return () => document.removeEventListener('pointerdown', listener, true);
}

const styles = StyleSheet.create({ waiting: { opacity: 0.5 } });
