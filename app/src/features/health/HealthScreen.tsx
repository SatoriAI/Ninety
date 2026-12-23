import { useQuery } from '@tanstack/react-query';

import { errText } from '@/api/errors';
import { healthQuery } from '@/api/queries';
import { Body, ErrorNote, Heading, Screen } from '@/components/ui';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';

export function HealthScreen() {
  return (
    <Screen>
      <Heading>{t('health.heading')}</Heading>
      <HealthStatus />
    </Screen>
  );
}

function HealthStatus() {
  const view = gate(useQuery(healthQuery()));
  switch (view.state) {
    case 'loading':
      return <Body>{t('health.loading')}</Body>;
    case 'error':
      return <ErrorNote>{errText(view.error, t)}</ErrorNote>;
    case 'content':
      return <Body>{view.data.status}</Body>;
  }
}
