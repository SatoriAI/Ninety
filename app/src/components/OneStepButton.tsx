import { useRef, useState, type ComponentRef } from 'react';
import { View, type GestureResponderEvent } from 'react-native';

import { isFromPointer } from '@/lib/isFromPointer';
import { beganRightAfterAnother } from '@/lib/recentPresses';

import { StatusLine } from './StatusLine';
import { Body, Button } from './ui';

type OneStepButtonProps = {
  children: string;
  disabled: boolean;
  onPress: () => void;
  /** What is said when a press was ignored. */
  ignored: string;
  /** What else is said under it. When it is given, null too, the line keeps its place. */
  says?: string | null;
};

/**
 * A button that acts at once, on a page that can move it under the hand. The second half of a double
 * press made elsewhere does nothing here, and the button says so. It is never kept waiting by a
 * press of its own.
 */
export function OneStepButton(props: OneStepButtonProps) {
  const { children, disabled, onPress, ignored, says } = props;
  const self = useRef<ComponentRef<typeof View>>(null);
  const [wasIgnored, setWasIgnored] = useState(false);

  function press(event: GestureResponderEvent) {
    const isTheRest = isFromPointer(event) && beganRightAfterAnother(self.current);
    setWasIgnored(isTheRest);
    if (!isTheRest) onPress();
  }

  return (
    <>
      <View ref={self}>
        <Button disabled={disabled} onPress={press}>
          {children}
        </Button>
      </View>
      {says === undefined ? (
        <View role="status">{wasIgnored && <Body>{ignored}</Body>}</View>
      ) : (
        <StatusLine>{wasIgnored ? ignored : (says ?? undefined)}</StatusLine>
      )}
    </>
  );
}
