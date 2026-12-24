import { useEffect, useRef, type ComponentRef } from 'react';
import { View } from 'react-native';

import { showAtTop } from '@/lib/showAtTop';

import { Heading } from './ui';

/** The heading of a screen that somebody is taken to, where reading it starts. */
export function FocusedHeading({ children }: { children: string }) {
  const heading = useRef<ComponentRef<typeof View>>(null);
  useEffect(() => showAtTop(heading.current), []);
  return (
    <View ref={heading} tabIndex={-1}>
      <Heading>{children}</Heading>
    </View>
  );
}
