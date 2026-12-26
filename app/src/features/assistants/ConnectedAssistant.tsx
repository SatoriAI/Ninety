import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { errText } from '@/api/errors';
import { LostAnswerError } from '@/api/lostAnswer';
import type { components } from '@/api/schema';
import { colors, spacing } from '@/components/tokens';
import { TwoSteps } from '@/components/TwoSteps';
import { Body, BulletList, ErrorNote } from '@/components/ui';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';

import { describeScope } from './describeScope';
import { Fact } from './Fact';
import { useEndAccess } from './useEndAccess';

/** One connected assistant, and the way to end its access. */
export function ConnectedAssistant({ item }: { item: components['schemas']['Assistant'] }) {
  const { client_name: name, client_host: host, scopes, created_at, expires_at } = item;
  const { send, last, isPending, error } = useEndAccess();
  const [armed, setArmed] = useState<'end' | null>(null);
  const isAbout = last?.variables?.id === item.id;
  return (
    <View
      role="article"
      aria-label={t('assistants.nameAndHost', { name, host })}
      style={styles.card}
    >
      <Fact label={t('connect.name')}>{name}</Fact>
      <Fact label={t('connect.clientHost')}>{host}</Fact>
      <Body>{t('assistants.may')}</Body>
      <BulletList items={scopes.map(describeScope)} />
      <Body>{t('assistants.since', { when: formatMoment(created_at, LOCALE) })}</Body>
      <Body>{t('assistants.until', { when: formatMoment(expires_at, LOCALE) })}</Body>
      <TwoSteps
        label={t('assistants.access', { name, host })}
        actions={[
          {
            name: 'end',
            first: t('assistants.end'),
            keep: t('assistants.keep'),
            confirm: t('assistants.confirm'),
            question: t('assistants.step', { name, host }),
            onConfirm: () => send(item),
          },
        ]}
        armed={armed}
        onArm={setArmed}
        busy={isPending}
      />
      <View role="status">{isAbout && isPending && <Body>{t('assistants.sending')}</Body>}</View>
      {isAbout && error && <ErrorNote>{failureOf(error)}</ErrorNote>}
    </View>
  );
}

function failureOf(error: Error): string {
  if (error instanceof LostAnswerError) return t('assistants.lost');
  return t('assistants.notEnded', { reason: errText(error, t) });
}

const styles = StyleSheet.create({
  card: { borderColor: colors.text, borderWidth: 1, gap: spacing.row, padding: spacing.section },
});
