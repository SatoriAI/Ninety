import { errText, hasCode } from '@/api/errors';
import { ErrorNote } from '@/components/ui';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { t } from '@/i18n/t';

import { LostAnswerError } from './useAccept';

/** Why accepting did not go through, and what the person can do. */
export function AcceptFailure({ error }: { error: Error }) {
  if (error instanceof LostAnswerError)
    return <ErrorNote>{t(error.readAgain ? 'accept.lost' : 'accept.lostUnread')}</ErrorNote>;
  return (
    <>
      <ErrorNote>{errText(error, t)}</ErrorNote>
      {hasCode(error, 'hevy_not_connected') && <ContinueWithHevy />}
    </>
  );
}
