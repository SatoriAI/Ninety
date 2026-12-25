import { StyleSheet, View } from 'react-native';

import { bodyLineHeight } from './tokens';
import { Body } from './ui';

/** Says how a request goes. It keeps its place while it is empty, so that nothing below it moves. */
export function StatusLine({ children }: { children?: string }) {
  return (
    <View role="status" style={styles.line}>
      {children !== undefined && <Body>{children}</Body>}
    </View>
  );
}

const styles = StyleSheet.create({ line: { minHeight: bodyLineHeight } });
