import { useState, type ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { components } from '@/api/schema';
import { Body, SectionHeading } from '@/components/ui';
import { bodyLineHeight, colors, controlHeight, fontSizes, spacing } from '@/components/tokens';
import { formatWeight } from '@/i18n/formatWeight';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';

type Schemas = components['schemas'];

/** Cards side by side where there is room for two. */
export function Cards({ children }: { children: ReactNode }) {
  return <View style={styles.cards}>{children}</View>;
}

export function Card({ name, children }: { name: string; children: ReactNode }) {
  return (
    <View role="article" aria-label={name} style={styles.card}>
      <SectionHeading>{name}</SectionHeading>
      {children}
    </View>
  );
}

/** A routine as planned. `name` says which one where there are two of the same routine. */
export function RoutineCard({ routine, name }: { routine: Schemas['RoutinePlan']; name?: string }) {
  return (
    <Card name={name ?? routine.name}>
      {routine.exercises.map((exercise) => (
        <Exercise key={exercise.track} exercise={exercise} />
      ))}
    </Card>
  );
}

function Exercise({ exercise }: { exercise: Schemas['ExercisePlan'] }) {
  const { name, week, training_max, sets, note } = exercise;
  return (
    <>
      <Text role="heading" aria-level={3} style={[styles.text, styles.strong]}>
        {t('preview.exercise', { name, week: String(week) })}
      </Text>
      <TrainingMax trainingMax={training_max} />
      <View>
        {sets.map((set, index) => (
          <PlannedSet key={`${index} ${set.load.explanation}`} set={set} />
        ))}
      </View>
      <Body>{t('preview.note')}</Body>
      <Text role="note" style={styles.note}>
        {note.join('\n')}
      </Text>
    </>
  );
}

export function TrainingMax({ trainingMax }: { trainingMax: Schemas['Explained'] }) {
  return (
    <>
      <Body>{t('preview.trainingMax', { weight: formatWeight(trainingMax.weight) })}</Body>
      <Body>{trainingMax.explanation}</Body>
    </>
  );
}

function PlannedSet({ set }: { set: Schemas['SetPlan'] }) {
  const [explained, setExplained] = useState(false);
  const reps = set.amrap ? 'preview.amrap' : set.reps === 1 ? 'preview.oneRep' : 'preview.reps';
  return (
    <View style={styles.set}>
      <Pressable
        role="button"
        aria-expanded={explained}
        onPress={() => setExplained(!explained)}
        style={styles.setRow}
      >
        <Text style={[styles.text, styles.role]}>{slugName('setRole', set.role)}</Text>
        <Text style={[styles.text, styles.reps]}>{t(reps, { reps: String(set.reps) })}</Text>
        <Text style={[styles.text, styles.strong, styles.load]}>
          {formatWeight(set.load.weight)}
        </Text>
      </Pressable>
      {explained && <Body>{set.load.explanation}</Body>}
    </View>
  );
}

const styles = StyleSheet.create({
  cards: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.section },
  card: {
    borderColor: colors.text,
    borderWidth: 1,
    flexBasis: 400,
    flexGrow: 1,
    flexShrink: 1,
    gap: spacing.row,
    padding: spacing.section,
  },
  text: { color: colors.text, fontSize: fontSizes.body, lineHeight: bodyLineHeight },
  strong: { fontWeight: '700' },
  set: { borderTopColor: colors.text, borderTopWidth: StyleSheet.hairlineWidth },
  setRow: {
    alignItems: 'center',
    flexDirection: 'row',
    gap: spacing.row,
    minHeight: controlHeight,
  },
  role: { flexBasis: 100 },
  reps: { flex: 1 },
  load: { textDecorationLine: 'underline' },
  note: {
    backgroundColor: colors.notice,
    color: colors.text,
    fontFamily: 'monospace',
    lineHeight: bodyLineHeight,
    padding: spacing.row,
  },
});
