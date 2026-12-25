import { useIsFetching, useQuery } from '@tanstack/react-query';
import { View } from 'react-native';

import { errText } from '@/api/errors';
import { changeQuery, keys, programQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { Body, Button, ErrorNote, SectionHeading, TextLink } from '@/components/ui';
import { Card, Cards } from '@/features/preview/RoutineCards';
import { AcceptFailure } from '@/features/proposals/AcceptFailure';
import { useAccept } from '@/features/proposals/useAccept';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';
import { gate } from '@/lib/gate';

import { describeRoutines, isWaitingForHevy } from './describeWrite';

type Schemas = components['schemas'];

/** The server tries again by itself, minutes apart, so asking more often shows nothing sooner. */
const READ_AGAIN_MS = 15_000;

/** What became of each routine of a change in Hevy. */
export function ChangeWrites({ id }: { id: string }) {
  const program = useQuery(programQuery()).data;
  const view = gate(
    useQuery({
      ...changeQuery(id),
      refetchInterval: ({ state }) => isWaitingForHevy(state.data, program) && READ_AGAIN_MS,
    }),
  );
  switch (view.state) {
    case 'loading':
      return <Body>{t('change.loading')}</Body>;
    case 'error':
      return <ErrorNote>{errText(view.error, t)}</ErrorNote>;
    case 'content':
      return <Writes change={view.data} program={program} />;
  }
}

type WritesProps = { change: Schemas['Change']; program: Schemas['Program'] | null | undefined };

function Writes({ change, program }: WritesProps) {
  const routines = describeRoutines(change, program);
  const owed = routines.some((routine) => routine.owed);
  const isSignedOutOfHevy = change.routines.some(({ failure }) => failure === 'hevy_not_connected');
  if (routines.length === 0) return null;
  return (
    <>
      <SectionHeading>{t('change.writes')}</SectionHeading>
      <View role="status">
        <Body>{t(owed ? 'change.unfinished' : 'change.finished')}</Body>
      </View>
      <Cards>
        {routines.map(({ session, name, sentences, takenBy }) => (
          <Card key={session} name={name}>
            {sentences.map((sentence) => (
              <Body key={sentence}>{sentence}</Body>
            ))}
            {takenBy && (
              <TextLink href={{ pathname: '/changes/[id]', params: { id: takenBy } }}>
                {t('write.takenBy')}
              </TextLink>
            )}
          </Card>
        ))}
      </Cards>
      {owed && isSignedOutOfHevy && <ContinueWithHevy />}
      {owed && change.proposal_id && <TryAgain proposalId={change.proposal_id} />}
    </>
  );
}

/** Accepting the same proposal again writes only what Hevy does not hold. */
function TryAgain({ proposalId }: { proposalId: string }) {
  const { accept, isPending, error, triedAt } = useAccept(proposalId);
  // Until the change is read again, nobody knows here what the try has done.
  const isReading = useIsFetching({ queryKey: keys.changes }) > 0;
  return (
    <>
      <Button disabled={isPending} onPress={() => accept(null)}>
        {t('change.tryAgain')}
      </Button>
      <View role="status">
        {isPending && <Body>{t('accept.writing')}</Body>}
        {triedAt && !isReading && (
          <Body>{t('change.triedAgain', { when: formatMoment(triedAt, LOCALE) })}</Body>
        )}
      </View>
      {error && !isPending && <AcceptFailure error={error} />}
    </>
  );
}
