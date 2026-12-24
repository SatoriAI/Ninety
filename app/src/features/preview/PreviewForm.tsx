import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import type { components } from '@/api/schema';
import { errText } from '@/api/errors';
import { Body, Button, ErrorNote, SectionHeading } from '@/components/ui';
import { spacing } from '@/components/tokens';
import { formatWeight } from '@/i18n/formatWeight';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';

import {
  METHODS,
  preferencesOf,
  readDraft,
  sampleRequest,
  typedLift,
  withLift,
  withSamplesOf,
  type Draft,
  type Offer,
  type PreviewRequest,
  type TypedLift,
} from './draft';
import { Choice, NumberField } from './fields';
import { Plan } from './Plan';
import {
  FIELD,
  liftField,
  problemsOf,
  repsField,
  withoutProblemsOf,
  type Problems,
} from './problems';
import { usePreview } from './usePreview';
import { weekName } from './weekName';

type ProgramPreview = components['schemas']['ProgramPreview'];

/** What asked for the plan: one of the buttons, or another unit or week. */
type Asker = 'samples' | 'choice' | 'submit';

export function PreviewForm({ offer }: { offer: Offer }) {
  const preview = usePreview();
  const [draft, setDraft] = useState<Draft>({ unit: 'kg', week: 1, lifts: {}, samples: false });
  const [problems, setProblems] = useState<Problems>({});
  const [asker, setAsker] = useState<Asker>('submit');
  const tracks = offer.tracks.map(({ track }) => track);
  const preferences = preferencesOf(offer, draft.unit);
  const refusal = <Refusal problems={problems} error={preview.error} />;

  /** Every plan, and every answer still on its way, is about the draft before the change. */
  function change(next: Draft, ...fields: string[]) {
    setDraft(next);
    setProblems(withoutProblemsOf(problems, fields));
    preview.reset();
  }

  /** Another unit or week. It asks again where there is a plan, an answer on its way or samples. */
  function choose(next: Draft, field: string) {
    change(next, field);
    if (preview.isPending && preview.variables.training_maxes === null)
      askForSamples(next, 'choice');
    else if (preview.isPending || preview.data || next.samples) askFor(next, 'choice');
  }

  function ask(request: PreviewRequest, onSuccess?: (plan: ProgramPreview) => void) {
    setProblems({});
    const onError = (error: Error) => setProblems(problemsOf(error, tracks));
    preview.mutate(request, { onSuccess, onError });
  }

  /** Samples nobody has changed are asked for as samples: each unit has its own. */
  function askFor(typed: Draft, by: Asker) {
    if (typed.samples) return askForSamples(typed, by);
    setAsker(by);
    const read = readDraft(offer, typed, t);
    if ('problems' in read) setProblems(read.problems);
    else ask(read.request);
  }

  function askForSamples(chosen: Draft, by: Asker) {
    setAsker(by);
    ask(sampleRequest(offer, chosen), (plan) => setDraft(withSamplesOf(chosen, plan)));
  }

  function submit() {
    if (!preview.isPending) askFor(draft, 'submit');
  }

  return (
    <>
      <Body>{t('preview.samplesHint')}</Body>
      <Button disabled={preview.isPending} onPress={() => askForSamples(draft, 'samples')}>
        {t('preview.useSamples')}
      </Button>
      {asker === 'samples' && refusal}
      <Choice
        label={t('preview.unit')}
        options={offer.defaults.map(({ bar }) => ({ value: bar.unit, label: bar.unit }))}
        value={draft.unit}
        onChange={(unit) => choose({ ...draft, unit }, FIELD.unit)}
        problems={problems[FIELD.unit]}
      />
      <Body>{t('preview.unitHint')}</Body>
      <Choice
        label={t('preview.weekLabel')}
        options={offer.weeks.map((week) => ({ value: week.week, label: weekName(week) }))}
        value={draft.week}
        onChange={(week) => choose({ ...draft, week }, FIELD.week)}
        problems={problems[FIELD.week]}
      />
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
              change(withLift(draft, track, typed), liftField(track), repsField(track))
            }
            onSubmit={submit}
            weightProblems={problems[liftField(track)]}
            repsProblems={problems[repsField(track)]}
          />
        ))}
      </View>

      <Button disabled={preview.isPending} onPress={submit}>
        {t('preview.submit')}
      </Button>
      {asker === 'submit' && refusal}
      <Plan
        plan={preview.data}
        pending={preview.isPending}
        failed={preview.isError || Object.keys(problems).length > 0}
        leads={asker !== 'choice'}
      />
    </>
  );
}

type LiftProps = {
  name: string;
  unit: string;
  typed: TypedLift;
  onChange: (change: Partial<TypedLift>) => void;
  onSubmit: () => void;
  weightProblems?: string[];
  repsProblems?: string[];
};

function Lift(props: LiftProps) {
  const { name, unit, typed, onChange, onSubmit, weightProblems, repsProblems } = props;
  return (
    <View style={styles.lift}>
      <Choice
        label={name}
        options={METHODS.map((method) => ({ value: method, label: t(`preview.method.${method}`) }))}
        value={typed.method}
        onChange={(method) => onChange({ method })}
      />
      <NumberField
        label={t(`preview.weight.${typed.method}`, { unit })}
        of={name}
        inputMode="decimal"
        value={typed.weight}
        onChange={(weight) => onChange({ weight })}
        onSubmit={onSubmit}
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
