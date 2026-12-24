import { Redirect } from 'expo-router';

import { useSignedIn } from '@/api/useSignedIn';
import { Body, Heading, Screen, TextLink } from '@/components/ui';
import { t } from '@/i18n/t';

import { ContinueWithHevy } from './ContinueWithHevy';

export function SignInScreen() {
  if (useSignedIn()) return <Redirect href="/" />;
  return (
    <Screen>
      <Heading>{t('signIn.heading')}</Heading>
      <Body>{t('signIn.intro')}</Body>
      <ContinueWithHevy />
      <TextLink href="/preview">{t('signIn.previewLink')}</TextLink>
      <TextLink href="/privacy">{t('signIn.privacyLink')}</TextLink>
    </Screen>
  );
}
