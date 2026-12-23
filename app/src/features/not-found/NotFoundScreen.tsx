import { Body, Heading, Screen, TextLink } from '@/components/ui';
import { t } from '@/i18n/t';

export function NotFoundScreen() {
  return (
    <Screen>
      <Heading>{t('notFound.heading')}</Heading>
      <Body>{t('notFound.body')}</Body>
      <TextLink href="/">{t('notFound.homeLink')}</TextLink>
    </Screen>
  );
}
