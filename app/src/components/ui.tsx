import { Link, type Href } from 'expo-router';
import type { ReactNode } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { colors, controlHeight, fontSizes, spacing } from './tokens';

type WithChildren = { children: ReactNode };

export function Screen({ children }: WithChildren) {
  return (
    <SafeAreaView style={styles.screen}>
      <View role="main" style={styles.column}>
        {children}
      </View>
    </SafeAreaView>
  );
}

export function Heading({ children }: WithChildren) {
  return (
    <Text role="heading" aria-level={1} style={styles.heading}>
      {children}
    </Text>
  );
}

export function Body({ children }: WithChildren) {
  return <Text style={styles.body}>{children}</Text>;
}

export function ErrorNote({ children }: WithChildren) {
  return (
    <Text role="alert" style={[styles.body, styles.error]}>
      {children}
    </Text>
  );
}

export function TextLink({ href, children }: WithChildren & { href: Href }) {
  return (
    <Link href={href} style={[styles.body, styles.link]}>
      {children}
    </Link>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.ground },
  column: { gap: spacing.row, padding: spacing.screen },
  heading: { color: colors.text, fontSize: fontSizes.heading, fontWeight: '700' },
  body: { color: colors.text, fontSize: fontSizes.body },
  error: { color: colors.danger },
  link: {
    alignSelf: 'flex-start',
    lineHeight: controlHeight,
    textDecorationLine: 'underline',
  },
});
