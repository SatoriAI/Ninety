import { useEffect, useRef, type ComponentRef, type ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { spacing } from '@/components/tokens';

type StepProps = {
  label: string;
  /** Whether it took the place of the button that was pressed, and the focus with it. */
  takesFocus: boolean;
  children: ReactNode;
};

/**
 * The buttons of one step. The focus goes to the group and not to a button: a key that is still
 * held down must not press the second step.
 */
export function Step({ label, takesFocus, children }: StepProps) {
  const group = useRef<ComponentRef<typeof View>>(null);
  useEffect(() => {
    if (takesFocus) group.current?.focus();
  }, [takesFocus]);
  return (
    <View ref={group} role="group" aria-label={label} tabIndex={-1} style={styles.step}>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  // The ring belongs to the buttons in it.
  step: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
});
