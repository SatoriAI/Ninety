import { useState } from 'react';

import type { components } from '@/api/schema';
import { t } from '@/i18n/t';

import {
  readDraft,
  sampleRequest,
  withSamplesOf,
  type Draft,
  type Offer,
  type PreviewRequest,
} from './draft';
import { useKeptDraft } from './keptDraft';
import { Plan } from './Plan';
import { problemsOf, withoutProblemsOf, type Problems } from './problems';
import { ProgramForm, type Asker } from './ProgramForm';
import { usePreview } from './usePreview';

type ProgramPreview = components['schemas']['ProgramPreview'];

export function PreviewForm({ offer }: { offer: Offer }) {
  const preview = usePreview();
  const [draft, setDraft] = useKeptDraft(offer);
  const [problems, setProblems] = useState<Problems>({});
  const [asker, setAsker] = useState<Asker>('submit');
  const tracks = offer.tracks.map(({ track }) => track);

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
      <ProgramForm
        offer={offer}
        draft={draft}
        problems={problems}
        refusal={{ by: asker, error: preview.error }}
        busy={preview.isPending}
        weeks
        submitLabel={t('preview.submit')}
        onChange={change}
        onChoose={choose}
        onSamples={() => askForSamples(draft, 'samples')}
        onSubmit={submit}
      />
      <Plan
        plan={preview.data}
        pending={preview.isPending}
        failed={preview.isError || Object.keys(problems).length > 0}
        leads={asker !== 'choice'}
      />
    </>
  );
}
