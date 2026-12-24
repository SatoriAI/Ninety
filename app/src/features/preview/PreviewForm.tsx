import { useRef, useState, type ComponentRef } from 'react';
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
  withTrainingMaxesOf,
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

export function PreviewForm({ offer }: { offer: Offer }) {
  const preview = usePreview();
  const status = useRef<ComponentRef<typeof View>>(null);
  const [draft, setDraft] = useState<Draft>({ unit: 'kg', week: 1, lifts: {} });
  const [problems, setProblems] = useState<Problems>({});
  const [askedForSamples, setAskedForSamples] = useState(false);
  const tracks = offer.tracks.map(({ track }) => track);
  const preferences = preferencesOf(offer, draft.unit);
  const refusal = <Refusal problems={problems} error={preview.error} />;

  /** Every plan, and every answer still on its way, is about the draft before the change. */
  function change(next: Draft, ...fields: string[]) {
    setDraft(next);
    setProblems(withoutProblemsOf(problems, fields));
    preview.reset();
  }

  function ask(request: PreviewRequest, onSuccess?: (plan: ProgramPreview) => void) {
    setProblems({});
    const onError = (error: Error) => setProblems(problemsOf(error, tracks));
    preview.mutate(request, { onSuccess, onError });
  }

  function submit() {
    if (preview.isPending) return;
    setAskedForSamples(false);
    const read = readDraft(offer, draft, t);
    if ('problems' in read) setProblems(read.problems);
    else ask(read.request);
  }

  function fillWithSamples() {
    setAskedForSamples(true);
    ask(sampleRequest(offer, draft), (plan) => {
      setDraft(withTrainingMaxesOf(draft, plan));
      // The plan stands below the four lifts, out of sight of the button.
      status.current?.focus();
    });
  }

  return (
    <>
      <Choice
        label={t('preview.unit')}
        options={offer.defaults.map(({ bar }) => ({ value: bar.unit, label: bar.unit }))}
        value={draft.unit}
        onChange={(unit) => change({ ...draft, unit }, FIELD.unit)}
        problems={problems[FIELD.unit]}
      />
      <Body>{t('preview.unitHint')}</Body>
      <Choice
        label={t('preview.weekLabel')}
        options={offer.weeks.map((week) => ({ value: week.week, label: weekName(week) }))}
        value={draft.week}
        onChange={(week) => change({ ...draft, week }, FIELD.week)}
        problems={problems[FIELD.week]}
      />
      <Body>
        {t('preview.defaults', {
          bar: formatWeight(preferences.bar),
          ratio: String(preferences.tm_ratio),
          supplemental: slugName('supplemental', preferences.supplemental),
        })}
      </Body>

      <SectionHeading>{t('preview.liftsHeading')}</SectionHeading>
      <Body>{t('preview.samplesHint')}</Body>
      <Button disabled={preview.isPending} onPress={fillWithSamples}>
        {t('preview.useSamples')}
      </Button>
      {askedForSamples && refusal}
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
      {!askedForSamples && refusal}
      <Plan
        plan={preview.data}
        pending={preview.isPending}
        failed={preview.isError || Object.keys(problems).length > 0}
        statusRef={status}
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

/** Beside the buttons: that something above is wrong, or why there is no answer at all. */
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
