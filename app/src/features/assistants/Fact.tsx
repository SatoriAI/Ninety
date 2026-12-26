import { StyleSheet, Text, View } from 'react-native';

import { bodyLineHeight, colors, fontSizes } from '@/components/tokens';
import { Body } from '@/components/ui';

type FactProps = { label: string; children: string };

/**
 * What an assistant says about itself, as plain text on a line of its own: whatever it wrote there
 * cannot be read as a part of a sentence of Ninety.
 */
export function Fact({ label, children }: FactProps) {
  return (
    <View>
      <Body>{label}</Body>
      <Text style={styles.said}>{children}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  said: {
    color: colors.text,
    fontSize: fontSizes.body,
    fontWeight: '700',
    lineHeight: bodyLineHeight,
    // Marks can be piled on a letter until they cover the lines above and below.
    overflow: 'hidden',
  },
});
