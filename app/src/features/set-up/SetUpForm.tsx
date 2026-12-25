import { useRouter } from 'expo-router';
import { useEffect, useState } from 'react';
import { View } from 'react-native';

import { waitingProposal } from '@/api/errors';
import { Body, Callout, TextLink } from '@/components/ui';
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
import { t } from '@/i18n/t';

import { useLatestProposing, useProposeProgram } from './useProposeProgram';

export function SetUpForm({ offer }: { offer: Offer }) {
  const router = useRouter();
  const samples = usePreview();
  const propose = useProposeProgram();
  const latest = useLatestProposing();
  // A request that was on its way when the form was opened is followed like one it sends itself.
  const [followed, setFollowed] = useState(latest?.status === 'pending' ? latest.id : null);
  const earlier = latest?.id === followed ? latest : undefined;
  const preparing = propose.isPending || earlier?.status === 'pending';
  const [draft, setDraft] = useKeptDraft(offer);
  const [problems, setProblems] = useState<Problems>({});
  const [asker, setAsker] = useState<Asker>('submit');
  const onError = (error: Error) => setProblems(problemsOf(error, tracks));

  const refused = earlier?.error;
  const tracks = offer.tracks.map(({ track }) => track);
  const shown = refused ? problemsOf(refused, tracks) : problems;
  const made = earlier?.proposal?.id;
  const holds = waitingProposal(propose.error ?? refused);
  useEffect(() => {
    if (made) router.replace({ pathname: '/proposals/[id]', params: { id: made } });
  }, [made, router]);

  function change(next: Draft, ...fields: string[]) {
    setDraft(next);
    setProblems(withoutProblemsOf(shown, fields));
    samples.reset();
    propose.reset();
    setFollowed(null);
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
    if (samples.isPending || preparing) return;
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
        problems={shown}
        refusal={{ by: asker, error: samples.error ?? propose.error ?? earlier?.error ?? null }}
        locked={preparing}
        busy={samples.isPending || preparing}
        weeks={false}
        submitLabel={t('setUp.submit')}
        notice={draft.samples && <Callout>{t('setUp.demo')}</Callout>}
        onChange={change}
        onChoose={choose}
        onSamples={() => fillWithSamples(draft, 'samples')}
        onSubmit={submit}
      />
      <View role="status">{preparing && <Body>{t('setUp.preparing')}</Body>}</View>
      {holds && (
        <TextLink href={{ pathname: '/proposals/[id]', params: { id: holds } }}>
          {t('setUp.waitingLink')}
        </TextLink>
      )}
    </>
  );
}
