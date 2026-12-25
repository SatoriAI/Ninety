import { errText, hasCode } from '@/api/errors';
import { LostAnswerError } from '@/api/lostAnswer';
import { ErrorNote } from '@/components/ui';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { t } from '@/i18n/t';

type WriteFailureProps = {
  error: Error;
  /** What is said when the answer was lost and the record was read again. */
  lost: string;
  /** Whether what the screen shows was read since, whatever became of the record asked about. */
  wasRead?: boolean;
};

/** Why a write did not go through, and what the person can do. */
export function WriteFailure({ error, lost, wasRead = false }: WriteFailureProps) {
  if (error instanceof LostAnswerError)
    return <ErrorNote>{error.readAgain || wasRead ? lost : t('write.lostUnread')}</ErrorNote>;
  return (
    <>
      <ErrorNote>{errText(error, t)}</ErrorNote>
      {hasCode(error, 'hevy_not_connected') && <ContinueWithHevy />}
    </>
  );
}
