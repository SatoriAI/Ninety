import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { components } from '@/api/schema';
import { useSignedIn } from '@/api/useSignedIn';
import { Body, SectionHeading } from '@/components/ui';
import { bodyLineHeight, colors, controlHeight, fontSizes, spacing } from '@/components/tokens';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { formatWeight } from '@/i18n/formatWeight';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';
import { showAtTop } from '@/lib/showAtTop';

type Schemas = components['schemas'];
type PlanProps = {
  plan: Schemas['ProgramPreview'] | undefined;
  pending: boolean;
  failed: boolean;
  /** Whether the plan was asked for with a button, which leads the person to it. */
  leads: boolean;
};

export function Plan({ plan, pending, failed, leads }: PlanProps) {
  const signedIn = useSignedIn();
  const status = useRef<ComponentRef<typeof View>>(null);
  const focused = plan !== undefined && leads;
  useEffect(() => {
    if (plan && leads) showAtTop(status.current);
  }, [plan, leads]);
  if (failed) return null;
  return (
    <>
      {/* Focused, a screen reader reads it already. Live as well, it would be read twice. */}
      <View ref={status} role={focused ? undefined : 'status'} tabIndex={-1}>
        <Body>
          {t(pending ? 'preview.planning' : plan ? 'preview.planned' : 'preview.nothing')}
        </Body>
      </View>
      {plan && (
        <>
          <View style={styles.cards}>
            {plan.routines.map((routine) => (
              <View
                key={routine.session}
                role="article"
                aria-label={routine.name}
                style={styles.card}
              >
                <SectionHeading>{routine.name}</SectionHeading>
                {routine.exercises.map((exercise) => (
                  <Exercise key={exercise.track} exercise={exercise} />
                ))}
              </View>
            ))}
          </View>
          {!signedIn && <ContinueWithHevy label={t('preview.signIn')} />}
        </>
      )}
    </>
  );
}

function Exercise({ exercise }: { exercise: Schemas['ExercisePlan'] }) {
  const { name, week, training_max, sets, note } = exercise;
  return (
    <>
      <Text role="heading" aria-level={3} style={[styles.text, styles.strong]}>
        {t('preview.exercise', { name, week: String(week) })}
      </Text>
      <Body>{t('preview.trainingMax', { weight: formatWeight(training_max.weight) })}</Body>
      <Body>{training_max.explanation}</Body>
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
