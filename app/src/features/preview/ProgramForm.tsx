import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { errText } from '@/api/errors';
import { Body, Button, ErrorNote, SectionHeading } from '@/components/ui';
import { spacing } from '@/components/tokens';
import { formatWeight } from '@/i18n/formatWeight';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';

import {
  METHODS,
  preferencesOf,
  typedLift,
  withLift,
  type Draft,
  type Offer,
  type TypedLift,
} from './draft';
import { Choice, NumberField } from './fields';
import { FIELD, liftField, repsField, type Problems } from './problems';
import { weekName } from './weekName';

/** What asked the API: one of the buttons, or another unit or week. */
export type Asker = 'samples' | 'choice' | 'submit';

type ProgramFormProps = {
  offer: Offer;
  draft: Draft;
  problems: Problems;
  /** Why there is no answer, shown beside what asked. */
  refusal: { by: Asker; error: Error | null };
  busy: boolean;
  /** While something is made of the numbers, they stay as they were sent. */
  locked?: boolean;
  /** A preview is of one week; a program starts in the first. */
  weeks: boolean;
  submitLabel: string;
  /** What has to be known before the numbers are sent. */
  notice?: ReactNode;
  onChange: (next: Draft, ...fields: string[]) => void;
  onChoose: (next: Draft, field: string) => void;
  onSamples: () => void;
  onSubmit: () => void;
};

/** The numbers of a program, for the preview and for setting one up. */
export function ProgramForm(props: ProgramFormProps) {
  const { offer, draft, problems, busy, locked = false, onChange, onChoose, onSubmit } = props;
  const preferences = preferencesOf(offer, draft.unit);
  const refusal = <Refusal problems={problems} error={props.refusal.error} />;
  const asker = props.refusal.by;
  return (
    <>
      <Body>{t('preview.samplesHint')}</Body>
      <Button disabled={busy} onPress={props.onSamples}>
        {t('preview.useSamples')}
      </Button>
      {asker === 'samples' && refusal}
      <Choice
        label={t('preview.unit')}
        options={offer.defaults.map(({ bar }) => ({ value: bar.unit, label: bar.unit }))}
        value={draft.unit}
        onChange={(unit) => onChoose({ ...draft, unit }, FIELD.unit)}
        locked={locked}
        problems={problems[FIELD.unit]}
      />
      <Body>{t('preview.unitHint')}</Body>
      {props.weeks && (
        <Choice
          label={t('preview.weekLabel')}
          options={offer.weeks.map((week) => ({ value: week.week, label: weekName(week) }))}
          value={draft.week}
          onChange={(week) => onChoose({ ...draft, week }, FIELD.week)}
          problems={problems[FIELD.week]}
        />
      )}
      {asker === 'choice' && refusal}
      <Body>
        {t('preview.defaults', {
          bar: formatWeight(preferences.bar),
          ratio: String(preferences.tm_ratio),
          supplemental: slugName('supplemental', preferences.supplemental),
        })}
      </Body>

      <SectionHeading>{t('preview.liftsHeading')}</SectionHeading>
      <Body>{t('preview.liftsHint')}</Body>
      <Body>{t('preview.trainingMaxHint')}</Body>
      <View style={styles.lifts}>
        {offer.tracks.map(({ track, name }) => (
          <Lift
            key={track}
            name={name}
            unit={draft.unit}
            typed={typedLift(draft, track)}
            onChange={(typed) =>
              onChange(withLift(draft, track, typed), liftField(track), repsField(track))
            }
            onSubmit={onSubmit}
            locked={locked}
            weightProblems={problems[liftField(track)]}
            repsProblems={problems[repsField(track)]}
          />
        ))}
      </View>

      {props.notice}
      <Button disabled={busy} onPress={onSubmit}>
        {props.submitLabel}
      </Button>
      {asker === 'submit' && refusal}
    </>
  );
}

type LiftProps = {
  name: string;
  unit: string;
  typed: TypedLift;
  onChange: (change: Partial<TypedLift>) => void;
  onSubmit: () => void;
  locked: boolean;
  weightProblems?: string[];
  repsProblems?: string[];
};

function Lift(props: LiftProps) {
  const { name, unit, typed, onChange, onSubmit, locked, weightProblems, repsProblems } = props;
  return (
    <View style={styles.lift}>
      <Choice
        label={name}
        options={METHODS.map((method) => ({ value: method, label: t(`preview.method.${method}`) }))}
        value={typed.method}
        onChange={(method) => onChange({ method })}
        locked={locked}
      />
      <NumberField
        label={t(`preview.weight.${typed.method}`, { unit })}
        of={name}
        inputMode="decimal"
        value={typed.weight}
        onChange={(weight) => onChange({ weight })}
        onSubmit={onSubmit}
        locked={locked}
        problems={weightProblems}
      />
      {typed.method === 'estimated_1rm' && (
        <NumberField
          label={t('preview.repsLabel')}
          of={name}
          inputMode="numeric"
          value={typed.reps}
          onChange={(reps) => onChange({ reps })}
          onSubmit={onSubmit}
          locked={locked}
          problems={repsProblems}
        />
      )}
    </View>
  );
}

/** Beside what asked: that something in the form is wrong, or why there is no answer at all. */
function Refusal({ problems, error }: { problems: Problems; error: Error | null }) {
  if (Object.keys(problems).length === 0)
    return error && <ErrorNote>{errText(error, t)}</ErrorNote>;
  const unplaced = problems[FIELD.form] ?? [t('preview.refused')];
  return unplaced.map((sentence) => <ErrorNote key={sentence}>{sentence}</ErrorNote>);
}

const styles = StyleSheet.create({
  lifts: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.screen },
  lift: { flexBasis: 360, flexGrow: 1, flexShrink: 1, gap: spacing.row },
});
