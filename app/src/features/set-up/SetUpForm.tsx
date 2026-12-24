import { useRouter } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import { hasCode } from '@/api/errors';
import { Body, Callout } from '@/components/ui';
import {
  readDraft,
  sampleRequest,
  withSamplesOf,
  type Draft,
  type Offer,
} from '@/features/preview/draft';
import { useKeptDraft } from '@/features/preview/keptDraft';
import { problemsOf, withoutProblemsOf, type Problems } from '@/features/preview/problems';
import { ProgramForm, type Asker } from '@/features/preview/ProgramForm';
import { usePreview } from '@/features/preview/usePreview';
import { HoldingProposals } from '@/features/proposals/HoldingProposals';
import { t } from '@/i18n/t';

import { useProposeProgram } from './useProposeProgram';

export function SetUpForm({ offer }: { offer: Offer }) {
  const router = useRouter();
  const samples = usePreview();
  const propose = useProposeProgram();
  const [draft, setDraft] = useKeptDraft(offer);
  const [problems, setProblems] = useState<Problems>({});
  const [asker, setAsker] = useState<Asker>('submit');
  const onError = (error: Error) =>
    setProblems(
      problemsOf(
        error,
        offer.tracks.map(({ track }) => track),
      ),
    );

  function change(next: Draft, ...fields: string[]) {
    setDraft(next);
    setProblems(withoutProblemsOf(problems, fields));
    samples.reset();
    propose.reset();
  }

  function choose(next: Draft, field: string) {
    change(next, field);
    if (samples.isPending || next.samples) fillWithSamples(next, 'choice');
  }

  function fillWithSamples(chosen: Draft, by: Asker) {
    setAsker(by);
    setProblems({});
    propose.reset();
    const onSuccess = (plan: Parameters<typeof withSamplesOf>[1]) =>
      setDraft(withSamplesOf(chosen, plan));
    samples.mutate(sampleRequest(offer, chosen), { onSuccess, onError });
  }

  function submit() {
    if (samples.isPending || propose.isPending) return;
    setAsker('submit');
    samples.reset();
    const read = draft.samples
      ? { request: sampleRequest(offer, draft) }
      : readDraft(offer, draft, t);
    if ('problems' in read) return setProblems(read.problems);
    setProblems({});
    propose.mutate(read.request, {
      onSuccess: ({ id }) => router.replace({ pathname: '/proposals/[id]', params: { id } }),
      onError,
    });
  }

  return (
    <>
      <ProgramForm
        offer={offer}
        draft={draft}
        problems={problems}
        refusal={{ by: asker, error: samples.error ?? propose.error }}
        locked={propose.isPending}
        busy={samples.isPending || propose.isPending}
        weeks={false}
        submitLabel={t('setUp.submit')}
        notice={draft.samples && <Callout>{t('setUp.demo')}</Callout>}
        onChange={change}
        onChoose={choose}
        onSamples={() => fillWithSamples(draft, 'samples')}
        onSubmit={submit}
      />
      <View role="status">{propose.isPending && <Body>{t('setUp.preparing')}</Body>}</View>
      {hasCode(propose.error, 'proposal_pending') && <HoldingProposals />}
    </>
  );
}
