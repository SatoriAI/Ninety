import {
  Body,
  BulletList,
  Callout,
  Heading,
  Screen,
  SectionHeading,
  TextLink,
} from '@/components/ui';
import { t } from '@/i18n/t';

export function PrivacyScreen() {
  return (
    <Screen>
      <Heading>{t('privacy.heading')}</Heading>
      <Callout>{t('privacy.draft')}</Callout>

      <SectionHeading>{t('privacy.operator.heading')}</SectionHeading>
      <Body>{t('privacy.operator.independent')}</Body>
      <Callout>{t('privacy.operator.contactPlaceholder')}</Callout>

      <SectionHeading>{t('privacy.access.heading')}</SectionHeading>
      <Body>{t('privacy.access.intro')}</Body>
      <BulletList
        items={[
          t('privacy.access.workouts'),
          t('privacy.access.routines'),
          t('privacy.access.exercises'),
        ]}
      />
      <Body>{t('privacy.access.nothingElse')}</Body>
      <Body>{t('privacy.access.profile')}</Body>

      <SectionHeading>{t('privacy.stored.heading')}</SectionHeading>
      <BulletList
        items={[
          t('privacy.stored.program'),
          t('privacy.stored.results'),
          t('privacy.stored.tokens'),
          t('privacy.stored.changeLog'),
          t('privacy.stored.proposals'),
          t('privacy.stored.identifiers'),
          t('privacy.stored.sessions'),
          t('privacy.stored.notifications'),
          t('privacy.stored.pushTokens'),
        ]}
      />

      <SectionHeading>{t('privacy.notStored.heading')}</SectionHeading>
      <BulletList
        items={[t('privacy.notStored.workouts'), t('privacy.notStored.bodyMeasurements')]}
      />

      <SectionHeading>{t('privacy.location.heading')}</SectionHeading>
      <Body>{t('privacy.location.host')}</Body>
      <Callout>{t('privacy.location.regionPlaceholder')}</Callout>

      <SectionHeading>{t('privacy.retention.heading')}</SectionHeading>
      <Body>{t('privacy.retention.duration')}</Body>
      <Body>{t('privacy.retention.lostAccess')}</Body>
      <Body>{t('privacy.retention.sessions')}</Body>
      <Body>{t('privacy.retention.deletion')}</Body>
      <Body>{t('privacy.retention.hevyListing')}</Body>
      <Body>{t('privacy.retention.routines')}</Body>
      <Callout>{t('privacy.retention.backupsPlaceholder')}</Callout>

      <SectionHeading>{t('privacy.limits.heading')}</SectionHeading>
      <BulletList
        items={[
          t('privacy.limits.combining'),
          t('privacy.limits.selling'),
          t('privacy.limits.training'),
        ]}
      />

      <SectionHeading>{t('privacy.assistants.heading')}</SectionHeading>
      <Body>{t('privacy.assistants.noModel')}</Body>
      <Body>{t('privacy.assistants.optional')}</Body>
      <Body>{t('privacy.assistants.dryRun')}</Body>
      <Body>{t('privacy.assistants.proposals')}</Body>
      <Body>{t('privacy.assistants.writes')}</Body>
      <Body>{t('privacy.assistants.never')}</Body>
      <Body>{t('privacy.assistants.provider')}</Body>

      <TextLink href="/">{t('privacy.homeLink')}</TextLink>
    </Screen>
  );
}
