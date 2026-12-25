import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { useRouter } from 'expo-router';

import { errText } from '@/api/errors';
import { programQuery, proposalsQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { Body, Button, ErrorNote, SectionHeading, TextLink } from '@/components/ui';
import { Card, Cards, TrainingMax } from '@/features/preview/RoutineCards';
import { ProposalLink } from '@/features/proposals/ProposalLink';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';

type Schemas = components['schemas'];

export function ProgramState() {
  const router = useRouter();
  const view = gate(useQuery(programQuery()));
  switch (view.state) {
    case 'loading':
      return <Body>{t('home.programLoading')}</Body>;
    case 'error':
      return <ErrorNote>{errText(view.error, t)}</ErrorNote>;
    case 'content':
      if (view.data === null)
        return <Button onPress={() => router.push('/set-up')}>{t('home.setUp')}</Button>;
      return <Standing program={view.data} />;
  }
}

function Standing({
  program: { program, demo, tracks, routines },
}: {
  program: Schemas['Program'];
}) {
  return (
    <>
      <SectionHeading>{slugName('program', program)}</SectionHeading>
      {demo && <Body>{t('home.demo')}</Body>}
      <Cards>
        {tracks.map((track) => (
          <Card key={track.track} name={track.name}>
            <Body>{t('position', { cycle: String(track.cycle), week: String(track.week) })}</Body>
            <TrainingMax trainingMax={track.training_max} />
            {track.pending_proposal_id && (
              <TextLink
                href={{ pathname: '/proposals/[id]', params: { id: track.pending_proposal_id } }}
              >
                {t('home.held', { lift: track.name })}
              </TextLink>
            )}
          </Card>
        ))}
      </Cards>
      <SectionHeading>{t('home.routines')}</SectionHeading>
      {routines.map(({ session, name, hevy, change_id }) => {
        const line = t('home.routine', { name, state: slugName('hevyWrite', hevy) });
        if (hevy === 'written') return <Body key={session}>{line}</Body>;
        return (
          <TextLink key={session} href={{ pathname: '/changes/[id]', params: { id: change_id } }}>
            {line}
          </TextLink>
        );
      })}
    </>
  );
}

export function PendingProposals() {
  const view = gate(useInfiniteQuery(proposalsQuery('pending')), (items) => items.length === 0);
  switch (view.state) {
    case 'loading':
      return <Body>{t('proposals.loading')}</Body>;
    case 'error':
      return <ErrorNote>{errText(view.error, t)}</ErrorNote>;
    case 'empty':
      return <Body>{t('home.noPending')}</Body>;
    case 'content':
      return view.data.map((proposal) => <ProposalLink key={proposal.id} proposal={proposal} />);
  }
}
