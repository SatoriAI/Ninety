import { Heading, Screen, SectionHeading, TextLink } from '@/components/ui';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { t } from '@/i18n/t';

import { HevyAccess } from './HevyAccess';
import { SignOut } from './SignOut';

/** The actions that the home page would move about. What is read here stands below them. */
export function AccessScreen() {
  return (
    <Screen>
      <Heading>{t('access.heading')}</Heading>
      <TextLink href="/">{t('access.homeLink')}</TextLink>
      <SignOut />
      <SectionHeading>{t('access.hevy')}</SectionHeading>
      <HevyAccess>
        <ContinueWithHevy />
      </HevyAccess>
    </Screen>
  );
}
