import { StyleSheet, View } from 'react-native';

import { errText, hasCode } from '@/api/errors';
import { LostAnswerError } from '@/api/lostAnswer';
import { spacing } from '@/components/tokens';
import { Body, BulletList, ErrorNote, SectionHeading, TextLink } from '@/components/ui';
import { useHevyWrite } from '@/features/changes/useHevyWrite';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';

import { describeState, nameWorkout } from './describeWorkout';
import { JudgingAction } from './JudgingAction';
import { failureLine } from './JudgingFailure';
import { lookingForNew, ModeChangedError } from './workoutActions';

/** What the API looks at in one go. Asking again looks at the same ones. */
const LOOKED_AT = 10;

/** Has Ninety ask Hevy for workouts that it was never told of. */
export function LookForNew() {
  const { write, isPending, made, madeAt, error } = useHevyWrite(lookingForNew());
  return (
    <>
      <SectionHeading>{t('newWorkouts.heading')}</SectionHeading>
      <BulletList items={[t('newWorkouts.does'), t('newWorkouts.limit')]} />
      <JudgingAction
        name="newWorkouts"
        busy={isPending}
        pending={isPending ? t('newWorkouts.pending') : null}
        says={
          error
            ? failureLine(error)
            : made && madeAt !== null
              ? sayFound(made.length, madeAt)
              : null
        }
        onAct={(check) => write(check)}
      />
    </>
  );
}

/** One line of the smallest screen, so that an answer moves nothing. */
function sayFound(count: number, at: number): string {
  if (count > 0) return t('newWorkouts.found', { count: String(count) });
  return t('newWorkouts.none', { when: formatWhen(at) });
}

/** What came of it, as the API answered, below every action so that it moves none of them. */
export function FoundWorkouts() {
  // Of the last look only, so there is nothing while Ninety looks again.
  const { made, madeAt, error } = useHevyWrite(lookingForNew());
  if (error) return <LookFailure error={error} />;
  if (!made?.length || madeAt === null) return null;
  return (
    <View role="group" aria-label={t('newWorkouts.foundHeading')} style={styles.found}>
      <SectionHeading>{t('newWorkouts.foundHeading')}</SectionHeading>
      <Body>{t('newWorkouts.stood', { when: formatWhen(madeAt) })}</Body>
      {made.map((workout) => (
        <Body key={workout.id}>
          {t('workouts.link', { name: nameWorkout(workout), state: describeState(workout) })}
        </Body>
      ))}
      {made.length >= LOOKED_AT && <Body>{t('newWorkouts.full')}</Body>}
    </View>
  );
}

function LookFailure({ error }: { error: Error }) {
  if (error instanceof ModeChangedError) return <ErrorNote>{t('judging.modeChanged')}</ErrorNote>;
  if (error instanceof LostAnswerError) return <ErrorNote>{t('newWorkouts.lost')}</ErrorNote>;
  return (
    <>
      <ErrorNote>{errText(error, t)}</ErrorNote>
      {/* A link, because the rows of the list stood here, and a button would send at once. */}
      {hasCode(error, 'hevy_not_connected') && (
        <TextLink href="/access">{t('home.reconnectLink')}</TextLink>
      )}
    </>
  );
}

const formatWhen = (at: number) => formatMoment(new Date(at).toISOString(), LOCALE);

const styles = StyleSheet.create({ found: { gap: spacing.row } });
