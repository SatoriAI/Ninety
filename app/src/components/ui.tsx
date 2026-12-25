import { Link, type Href } from 'expo-router';
import type { ReactNode } from 'react';
import {
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  type GestureResponderEvent,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { bodyLineHeight, colors, controlHeight, fontSizes, spacing } from './tokens';

type WithChildren = { children: ReactNode };

export function Screen({ children }: WithChildren) {
  return (
    <SafeAreaView style={styles.screen}>
      <ScrollView>
        <View role="main" style={styles.column}>
          {children}
        </View>
      </ScrollView>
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

export function SectionHeading({ children }: WithChildren) {
  return (
    <Text role="heading" aria-level={2} style={styles.sectionHeading}>
      {children}
    </Text>
  );
}

export function Body({ children }: WithChildren) {
  return <Text style={styles.body}>{children}</Text>;
}

export function BulletList({ items }: { items: string[] }) {
  return (
    <View role="list" style={styles.list}>
      {items.map((item) => (
        <View key={item} role="listitem" style={styles.listItem}>
          <Text aria-hidden style={styles.body}>
            {'\u2022'}
          </Text>
          <Text style={[styles.body, styles.listText]}>{item}</Text>
        </View>
      ))}
    </View>
  );
}

export function Callout({ children }: WithChildren) {
  return (
    <View role="note" style={styles.callout}>
      <Text style={[styles.body, styles.calloutText]}>{children}</Text>
    </View>
  );
}

export function ErrorNote({ children }: WithChildren) {
  return (
    <Text role="alert" style={[styles.body, styles.error]}>
      {children}
    </Text>
  );
}

type ButtonProps = {
  children: string;
  disabled?: boolean;
  onPress: (event: GestureResponderEvent) => void;
  onPressIn?: (event: GestureResponderEvent) => void;
  /** The element that says more about it. */
  describedBy?: string;
};

export function Button(props: ButtonProps) {
  const { children, disabled = false, onPress, onPressIn, describedBy } = props;
  return (
    <Pressable
      role="button"
      disabled={disabled}
      onPress={onPress}
      onPressIn={onPressIn}
      aria-describedby={describedBy}
      style={[styles.button, disabled && styles.buttonDisabled]}
    >
      <Text style={[styles.body, styles.buttonText]}>{children}</Text>
    </Pressable>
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
  // Longer lines are hard to read, and two cards still stand side by side.
  column: {
    alignSelf: 'center',
    gap: spacing.row,
    maxWidth: 1008,
    padding: spacing.screen,
    width: '100%',
  },
  heading: { color: colors.text, fontSize: fontSizes.heading, fontWeight: '700' },
  sectionHeading: {
    color: colors.text,
    fontSize: fontSizes.section,
    fontWeight: '700',
    marginTop: spacing.section,
  },
  body: { color: colors.text, fontSize: fontSizes.body, lineHeight: bodyLineHeight },
  list: { gap: spacing.row },
  listItem: { flexDirection: 'row', gap: spacing.row },
  listText: { flex: 1 },
  callout: {
    backgroundColor: colors.notice,
    borderColor: colors.noticeEdge,
    borderWidth: 2,
    padding: spacing.row,
  },
  calloutText: { fontWeight: '700' },
  error: { color: colors.danger },
  button: {
    alignItems: 'center',
    borderColor: colors.text,
    borderWidth: 2,
    justifyContent: 'center',
    minHeight: controlHeight,
    padding: spacing.row,
  },
  buttonDisabled: { opacity: 0.5 },
  buttonText: { fontWeight: '700', textAlign: 'center' },
  link: {
    alignSelf: 'flex-start',
    lineHeight: controlHeight,
    textDecorationLine: 'underline',
  },
});
