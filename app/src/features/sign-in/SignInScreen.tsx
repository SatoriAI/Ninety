import { Redirect } from 'expo-router';
import { View } from 'react-native';

import { useAccountDeleted, useSignedIn } from '@/api/useSignedIn';
import { Body, Callout, Heading, Screen, TextLink } from '@/components/ui';
import { t } from '@/i18n/t';
import { useShowWhenNew } from '@/lib/useShowWhenNew';

import { ContinueWithHevy } from './ContinueWithHevy';

export function SignInScreen() {
  const wasDeleted = useAccountDeleted();
  const deleted = useShowWhenNew(wasDeleted, false);
  if (useSignedIn()) return <Redirect href="/" />;
  return (
    <Screen>
      <Heading>{t('signIn.heading')}</Heading>
      {wasDeleted && (
        <View ref={deleted} tabIndex={-1}>
          <Callout>{t('signIn.deleted')}</Callout>
        </View>
      )}
      <Body>{t('signIn.intro')}</Body>
      <ContinueWithHevy />
      <TextLink href="/preview">{t('signIn.previewLink')}</TextLink>
      <TextLink href="/privacy">{t('signIn.privacyLink')}</TextLink>
    </Screen>
  );
}
