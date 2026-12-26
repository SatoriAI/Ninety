import { Redirect } from 'expo-router';
import { useEffect } from 'react';

import { errText } from '@/api/errors';
import { useSignedIn } from '@/api/useSignedIn';
import { Body, ErrorNote, Heading, Screen } from '@/components/ui';
import { hasKeptRequest } from '@/features/assistants/keptRequest';
import { t } from '@/i18n/t';

import { ContinueWithHevy } from './ContinueWithHevy';
import { NotReturnedError } from './finishSignIn';
import { useFinishSignIn } from './useSignIn';

export function ReturnScreen() {
  const signedIn = useSignedIn();
  const { mutate, error, isSuccess } = useFinishSignIn();
  useEffect(() => mutate(), [mutate]);

  const notReturned = error instanceof NotReturnedError ? error : null;
  // Nothing was asked of the API, so the session there was still stands. The home page says why.
  if (signedIn && notReturned?.reason)
    return <Redirect href={{ pathname: '/', params: { sign_in_error: notReturned.reason } }} />;
  // An assistant sent this person here, and its request still waits for them.
  if (isSuccess) return <Redirect href={hasKeptRequest() ? '/connect' : '/'} />;
  if (signedIn && notReturned) return <Redirect href="/" />;
  if (!error) {
    return (
      <Screen>
        <Body>{t('signInReturn.finishing')}</Body>
      </Screen>
    );
  }
  return (
    <Screen>
      <Heading>{t('signInReturn.heading')}</Heading>
      <ErrorNote>{notReturned ? t(notReturned.messageKey) : errText(error, t)}</ErrorNote>
      <ContinueWithHevy />
    </Screen>
  );
}
