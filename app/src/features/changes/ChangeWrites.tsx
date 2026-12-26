import { useQuery } from '@tanstack/react-query';
import { useRef, type ComponentRef } from 'react';
import { StyleSheet, View } from 'react-native';

import { errText, UnreachableError } from '@/api/errors';
import { LostAnswerError } from '@/api/lostAnswer';
import { changeQuery, programQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { spacing } from '@/components/tokens';
import { Body, Button, ErrorNote, SectionHeading, TextLink } from '@/components/ui';
import { Card, Cards } from '@/features/preview/RoutineCards';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { LOCALE, t } from '@/i18n/t';
import { focusInPlace } from '@/lib/focusInPlace';
import { formatMoment } from '@/lib/formatDate';
import { gate } from '@/lib/gate';
import { useOnce } from '@/lib/useOnce';

import { describeRoutines, isWaitingForHevy } from './describeWrite';
import { accepting, undoing, useHevyWrite } from './useHevyWrite';
import { WriteFailure } from './WriteFailure';

type Schemas = components['schemas'];

/** The server tries again by itself, minutes apart, so asking more often shows nothing sooner. */
const READ_AGAIN_MS = 15_000;

/** What became of each routine of a change in Hevy. */
export function ChangeWrites({ id }: { id: string }) {
  const section = useRef<ComponentRef<typeof View>>(null);
  const program = useQuery(programQuery()).data;
  const query = useQuery({
    ...changeQuery(id),
    refetchInterval: ({ state }) => isWaitingForHevy(state.data, program) && READ_AGAIN_MS,
  });
  // A read that failed, or that waits for a connection, leaves an old answer behind. Elsewhere that
  // is kept on the screen. Here it would say what Hevy holds, and nobody knows that any more.
  const isOutdated = query.data && (query.isRefetchError || query.isPaused);
  const view = gate(isOutdated ? { ...query, data: undefined } : query);
  // The connection can come back by itself, and then the button would go from under a hand.
  const wasUnread = useOnce(view.state === 'error');
  if (query.data?.routines.length === 0) return null;
  return (
    // It stays through every state, so the focus can wait here while the buttons cannot hold it.
    <View
      ref={section}
      role="group"
      aria-label={t('change.writes')}
      tabIndex={-1}
      style={styles.section}
    >
      <SectionHeading>{t('change.writes')}</SectionHeading>
      {wasUnread && (
        <Button
          disabled={query.fetchStatus === 'fetching'}
          onPress={() => {
            focusInPlace(section.current);
            void query.refetch();
          }}
        >
          {t('change.readAgain')}
        </Button>
      )}
      {view.state === 'loading' && <Body>{t('change.loading')}</Body>}
      {view.state === 'error' && (
        <ErrorNote>
          {t('change.unread', { reason: errText(view.error ?? new UnreachableError(null), t) })}
        </ErrorNote>
      )}
      {view.state === 'content' && (
        <Writes
          change={view.data}
          program={program}
          readAt={query.dataUpdatedAt}
          onTry={() => focusInPlace(section.current)}
        />
      )}
    </View>
  );
}

type WritesProps = {
  change: Schemas['Change'];
  program: Schemas['Program'] | null | undefined;
  /** When `change` was read. */
  readAt: number;
  onTry: () => void;
};

/** Trying again sends the operation that made the change, which writes only what Hevy lacks. */
function Writes({ change, program, readAt, onTry }: WritesProps) {
  const routines = describeRoutines(change, program);
  const owed = routines.some((routine) => routine.owed);
  const { proposal_id, undoes } = change;
  const operation = undoes === null ? accepting(proposal_id ?? '') : undoing(undoes);
  const { write, isPending, error, tried } = useHevyWrite(operation);
  // What a try has done is known only from a read that came after it.
  const settledAt = error instanceof LostAnswerError ? error.at : tried;
  if (settledAt !== null && readAt < settledAt) return <Body>{t('change.loading')}</Body>;
  const isSignedOutOfHevy = change.routines.some(({ failure }) => failure === 'hevy_not_connected');
  return (
    <>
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
      {owed && (
        <>
          <Button
            disabled={isPending}
            onPress={() => {
              onTry();
              write(null);
            }}
          >
            {t('change.tryAgain')}
          </Button>
          <View role="status">
            {isPending && <Body>{t('accept.writing')}</Body>}
            {tried !== null && (
              <Body>
                {t('change.triedAgain', {
                  when: formatMoment(new Date(tried).toISOString(), LOCALE),
                })}
              </Body>
            )}
          </View>
          {/* The routines above are from a read that came after the try. */}
          {error && <WriteFailure error={error} lost={t('change.lost')} wasRead />}
        </>
      )}
    </>
  );
}

const styles = StyleSheet.create({
  // The ring belongs to the controls in it.
  section: { gap: spacing.row, outlineStyle: 'solid', outlineWidth: 0 },
});
