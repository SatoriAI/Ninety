import { errText, hasCode } from '@/api/errors';
import { ErrorNote } from '@/components/ui';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { t } from '@/i18n/t';

import { LostAnswerError } from './useHevyWrite';

type WriteFailureProps = {
  error: Error;
  /** What is said when the answer was lost and the record was read again. */
  lost: string;
};

/** Why a write did not go through, and what the person can do. */
export function WriteFailure({ error, lost }: WriteFailureProps) {
  if (error instanceof LostAnswerError)
    return <ErrorNote>{error.readAgain ? lost : t('write.lostUnread')}</ErrorNote>;
  return (
    <>
      <ErrorNote>{errText(error, t)}</ErrorNote>
      {hasCode(error, 'hevy_not_connected') && <ContinueWithHevy />}
    </>
  );
}
