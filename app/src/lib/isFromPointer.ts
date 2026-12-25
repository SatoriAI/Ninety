import type { GestureResponderEvent } from 'react-native';

/**
 * The browser counts the clicks of a pointer. It counts none for a key, a screen reader or a voice
 * command, and those need no wait: no gesture of a hand can come this way. A native press has no
 * count and waits like a pointer.
 */
export function isFromPointer({ nativeEvent }: GestureResponderEvent): boolean {
  return !('detail' in nativeEvent) || nativeEvent.detail !== 0;
}
