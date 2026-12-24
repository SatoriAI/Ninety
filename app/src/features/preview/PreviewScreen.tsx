import { Body, Heading, Screen, TextLink } from '@/components/ui';
import { t } from '@/i18n/t';

import { PreviewForm } from './PreviewForm';
import { Programs } from './Programs';

export function PreviewScreen() {
  return (
    <Screen>
      <Heading>{t('preview.heading')}</Heading>
      <Body>{t('preview.intro')}</Body>
      <Programs form={PreviewForm} />
      <TextLink href="/">{t('preview.homeLink')}</TextLink>
    </Screen>
  );
}
