import { Body, Heading, Screen, TextLink } from '@/components/ui';
import { Programs } from '@/features/preview/Programs';
import { t } from '@/i18n/t';

import { SetUpForm } from './SetUpForm';

export function SetUpScreen() {
  return (
    <Screen>
      <Heading>{t('setUp.heading')}</Heading>
      <Body>{t('setUp.intro')}</Body>
      <Programs form={SetUpForm} />
      <TextLink href="/">{t('setUp.homeLink')}</TextLink>
    </Screen>
  );
}
