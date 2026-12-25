import { useEffect, useRef, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { showAtTop } from '@/lib/showAtTop';

import { Heading } from './ui';

/** The heading of a screen that somebody is taken to, where reading it starts. */
export function FocusedHeading({ children }: { children: string }) {
  const heading = useRef<ComponentRef<typeof View>>(null);
  useEffect(() => showAtTop(heading.current), []);
  return (
    <View ref={heading} tabIndex={-1} style={styles.heading}>
      <Heading>{children}</Heading>
    </View>
  );
}

const styles = StyleSheet.create({
  // Nothing can be done with it, and after a reload the browser would draw a ring around it. The
  // browser's own style of outline ignores the width, so the style is given too.
  heading: { outlineStyle: 'solid', outlineWidth: 0 },
});
