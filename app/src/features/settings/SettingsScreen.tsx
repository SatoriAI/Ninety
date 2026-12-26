import { useQuery } from '@tanstack/react-query';

import { errText } from '@/api/errors';
import { settingsQuery } from '@/api/queries';
import {
  Body,
  Button,
  Callout,
  ErrorNote,
  Heading,
  Screen,
  SectionHeading,
  TextLink,
} from '@/components/ui';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';
import { isAnswered } from '@/lib/isAnswered';

import { DeleteAccount } from './DeleteAccount';
import { SwitchControl } from './SwitchControl';

export function SettingsScreen() {
  // It stands below the switches, which would push it away from under a hand when they come.
  const isRead = isAnswered(useQuery(settingsQuery()));
  return (
    <Screen>
      <Heading>{t('settings.heading')}</Heading>
      <Switches />
      {isRead && (
        <>
          <SectionHeading>{t('delete.heading')}</SectionHeading>
          <DeleteAccount />
        </>
      )}
      <TextLink href="/">{t('settings.homeLink')}</TextLink>
    </Screen>
  );
}

function Switches() {
  const settings = useQuery(settingsQuery());
  const view = gate(settings);
  switch (view.state) {
    case 'loading':
      return <Body>{t('settings.loading')}</Body>;
    case 'error':
      return (
        <>
          <ErrorNote>{errText(view.error, t)}</ErrorNote>
          <Button onPress={() => void settings.refetch()}>{t('record.tryAgain')}</Button>
        </>
      );
    case 'content':
      return (
        <>
          <SectionHeading>{t('automatic.heading')}</SectionHeading>
          <SwitchControl
            name="automatic"
            on={view.data.automatic}
            says={[
              t('automatic.does'),
              t('automatic.missed'),
              t('automatic.held'),
              t('automatic.log'),
              t('automatic.asks'),
              t('automatic.assistants'),
              t('automatic.left'),
              t('automatic.starts'),
              t('automatic.creates'),
              t('automatic.stops'),
            ]}
          />
          <SectionHeading>{t('mcp_writes.heading')}</SectionHeading>
          <Callout>{t('mcp_writes.today')}</Callout>
          <TextLink href="/settings/assistants">{t('settings.assistantsLink')}</TextLink>
          <SwitchControl
            name="mcp_writes"
            on={view.data.mcp_writes}
            says={[
              t('mcp_writes.does'),
              t('mcp_writes.first'),
              t('mcp_writes.without'),
              t('mcp_writes.never'),
              t('mcp_writes.stops'),
            ]}
          />
          <SectionHeading>{t('paused.heading')}</SectionHeading>
          <SwitchControl
            name="paused"
            on={view.data.paused}
            says={[t('paused.does'), t('paused.later'), t('paused.goesOn')]}
          />
        </>
      );
  }
}
