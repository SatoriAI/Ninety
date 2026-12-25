import { useEffect, useRef, type ComponentRef } from 'react';
import type { View } from 'react-native';

import { showAtTop } from './showAtTop';

/** For an element that says `value`. It gets the focus when that changes while the screen is open. */
export function useShowWhenNew(value: string | boolean | null) {
  const element = useRef<ComponentRef<typeof View>>(null);
  const shown = useRef(value);
  useEffect(() => {
    if (shown.current === value) return;
    shown.current = value;
    showAtTop(element.current);
  }, [value]);
  return element;
}
