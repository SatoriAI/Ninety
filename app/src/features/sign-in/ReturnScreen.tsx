import { Redirect } from 'expo-router';
import { useEffect } from 'react';

import { errText } from '@/api/errors';
import { useSignedIn } from '@/api/useSignedIn';
import { Body, ErrorNote, Heading, Screen } from '@/components/ui';
import { t } from '@/i18n/t';

import { ContinueWithHevy } from './ContinueWithHevy';
import { NotReturnedError } from './finishSignIn';
import { useFinishSignIn } from './useSignIn';

export function ReturnScreen() {
  const signedIn = useSignedIn();
  const { mutate, error, isSuccess } = useFinishSignIn();
  useEffect(() => mutate(), [mutate]);

  const reason = error instanceof NotReturnedError ? error.messageKey : null;
  // Nothing was asked of the API, so the session there was still stands.
  if (isSuccess || (signedIn && reason)) return <Redirect href="/" />;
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
      <ErrorNote>{reason ? t(reason) : errText(error, t)}</ErrorNote>
      <ContinueWithHevy />
    </Screen>
  );
}
