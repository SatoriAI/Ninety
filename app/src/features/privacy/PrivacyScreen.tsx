import {
  Body,
  BulletList,
  Callout,
  Heading,
  Screen,
  SectionHeading,
  TextLink,
} from '@/components/ui';

import { say } from './say';

export function PrivacyScreen() {
  return (
    <Screen>
      <Heading>{say('privacy.heading')}</Heading>
      <Callout>{say('privacy.draft')}</Callout>

      <SectionHeading>{say('privacy.operator.heading')}</SectionHeading>
      <Body>{say('privacy.operator.independent')}</Body>
      <Callout>{say('privacy.operator.contactPlaceholder')}</Callout>

      <SectionHeading>{say('privacy.access.heading')}</SectionHeading>
      <Body>{say('privacy.access.intro')}</Body>
      <BulletList
        items={[
          say('privacy.access.workouts'),
          say('privacy.access.routines'),
          say('privacy.access.exercises'),
        ]}
      />
      <Body>{say('privacy.access.nothingElse')}</Body>
      <Body>{say('privacy.access.profile')}</Body>

      <SectionHeading>{say('privacy.stored.heading')}</SectionHeading>
      <BulletList
        items={[
          say('privacy.stored.program'),
          say('privacy.stored.results'),
          say('privacy.stored.tokens'),
          say('privacy.stored.changeLog'),
          say('privacy.stored.proposals'),
          say('privacy.stored.copy'),
          say('privacy.stored.identifiers'),
          say('privacy.stored.sessions'),
          say('privacy.stored.assistants'),
          say('privacy.stored.assistantRequests'),
          say('privacy.stored.addresses'),
          say('privacy.stored.logs'),
          say('privacy.stored.notifications'),
          say('privacy.stored.pushTokens'),
          say('privacy.stored.browser'),
        ]}
      />

      <SectionHeading>{say('privacy.notStored.heading')}</SectionHeading>
      <BulletList
        items={[say('privacy.notStored.workouts'), say('privacy.notStored.bodyMeasurements')]}
      />

      <SectionHeading>{say('privacy.location.heading')}</SectionHeading>
      <Body>{say('privacy.location.host')}</Body>
      <Callout>{say('privacy.location.regionPlaceholder')}</Callout>

      <SectionHeading>{say('privacy.retention.heading')}</SectionHeading>
      <Body>{say('privacy.retention.duration')}</Body>
      <BulletList
        items={[
          say('privacy.retention.notifications'),
          say('privacy.retention.otherWorkouts'),
          say('privacy.retention.copy'),
          say('privacy.retention.sessions'),
          say('privacy.retention.signIns'),
          say('privacy.retention.assistantRequests'),
          say('privacy.retention.assistantProposals'),
        ]}
      />
      <Body>{say('privacy.retention.daily')}</Body>
      <Body>{say('privacy.retention.lostAccess')}</Body>
      <Body>{say('privacy.retention.deletion')}</Body>
      <Body>{say('privacy.retention.hevyListing')}</Body>
      <Body>{say('privacy.retention.routines')}</Body>
      <Body>{say('privacy.retention.lateWrite')}</Body>
      <Callout>{say('privacy.retention.backupsPlaceholder')}</Callout>
      <Callout>{say('privacy.retention.logsPlaceholder')}</Callout>

      <SectionHeading>{say('privacy.limits.heading')}</SectionHeading>
      <BulletList
        items={[
          say('privacy.limits.combining'),
          say('privacy.limits.selling'),
          say('privacy.limits.training'),
        ]}
      />

      <SectionHeading>{say('privacy.assistants.heading')}</SectionHeading>
      <Body>{say('privacy.assistants.noModel')}</Body>
      <Body>{say('privacy.assistants.optional')}</Body>
      <Body>{say('privacy.assistants.proposals')}</Body>
      <Body>{say('privacy.assistants.writes')}</Body>
      <Body>{say('privacy.assistants.never')}</Body>
      <Body>{say('privacy.assistants.provider')}</Body>

      <TextLink href="/">{say('privacy.homeLink')}</TextLink>
    </Screen>
  );
}
