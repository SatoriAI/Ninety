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
import { useOnce } from '@/lib/useOnce';

import { DeleteAccount } from './DeleteAccount';
import { SwitchControl } from './SwitchControl';

export function SettingsScreen() {
  const settings = useQuery(settingsQuery());
  // Switches that come late stand below everything, where they push nothing away.
  const areLate = useOnce(isAnswered(settings) && !settings.data);
  const deletion = (
    <>
      <SectionHeading>{t('delete.heading')}</SectionHeading>
      <DeleteAccount />
    </>
  );
  return (
    <Screen>
      <Heading>{t('settings.heading')}</Heading>
      <TextLink href="/">{t('settings.homeLink')}</TextLink>
      {areLate && (
        <>
          {/* Above what acts, and it stays when they were read: nothing comes where it stands. */}
          <Body>{t('settings.late')}</Body>
          <Button onPress={() => void settings.refetch()}>{t('settings.readAgain')}</Button>
          {deletion}
        </>
      )}
      <Switches />
      {!areLate && settings.data && deletion}
    </Screen>
  );
}

function Switches() {
  const view = gate(useQuery(settingsQuery()));
  switch (view.state) {
    case 'loading':
      return <Body>{t('settings.loading')}</Body>;
    case 'error':
      return <ErrorNote>{errText(view.error, t)}</ErrorNote>;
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
