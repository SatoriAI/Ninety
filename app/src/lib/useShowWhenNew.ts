import { useEffect, useRef, type ComponentRef } from 'react';
import type { View } from 'react-native';

import { showAtTop } from './showAtTop';

/**
 * For an element that says `value`. It gets the focus when that changes while the screen is open, or
 * when the screen opens with something else than `usual`.
 */
export function useShowWhenNew(value: string | boolean | null, usual = value) {
  const element = useRef<ComponentRef<typeof View>>(null);
  const shown = useRef(usual);
  useEffect(() => {
    if (shown.current === value) return;
    shown.current = value;
    showAtTop(element.current);
  }, [value]);
  return element;
}
