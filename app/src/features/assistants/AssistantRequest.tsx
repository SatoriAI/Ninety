import { useState } from 'react';
import { View } from 'react-native';

import { errText } from '@/api/errors';
import type { components } from '@/api/schema';
import { FocusedHeading } from '@/components/FocusedHeading';
import { OneStepButton } from '@/components/OneStepButton';
import { TwoSteps } from '@/components/TwoSteps';
import { Body, BulletList, Callout, ErrorNote, SectionHeading } from '@/components/ui';
import { RETENTION } from '@/features/privacy/retention';
import { t } from '@/i18n/t';

import { canBeApproved, describeScope } from './describeScope';
import { Fact } from './Fact';
import type { Decision } from './useDecision';

type AssistantRequestProps = {
  asked: components['schemas']['AssistantRequest'];
  decision: Decision;
};

/** What an assistant asks for, all of it before the two ways to answer. */
export function AssistantRequest({ asked, decision }: AssistantRequestProps) {
  const { client_name, client_host, redirect_host, redirect_uri, loopback, scopes } = asked;
  const { decide, isPending, refusal } = decision;
  const [armed, setArmed] = useState<'approve' | null>(null);
  return (
    <>
      <FocusedHeading>{t('connect.heading')}</FocusedHeading>
      <Fact label={t('connect.name')}>{client_name}</Fact>
      <Body>{t('connect.nameChosen')}</Body>
      <Fact label={t('connect.clientHost')}>{client_host}</Fact>
      <Fact label={t('connect.redirectHost')}>{redirect_host}</Fact>
      <Fact label={t('connect.redirectUri')}>{redirect_uri}</Fact>
      {loopback && <Callout>{t('connect.loopback')}</Callout>}

      <SectionHeading>{t('connect.asks')}</SectionHeading>
      <BulletList items={scopes.map(describeScope)} />

      <SectionHeading>{t('connect.before')}</SectionHeading>
      <BulletList
        items={[
          t('connect.whose'),
          t('connect.provider'),
          t('connect.noWrites'),
          t('connect.lasts', { days: String(RETENTION.sessionDays) }),
        ]}
      />

      {/* Above the two steps, which may put a button where nothing stood but nothing in its place. */}
      <OneStepButton
        disabled={isPending}
        onPress={() => decide(false, asked)}
        ignored={t('connect.ignored')}
      >
        {t('connect.refuse')}
      </OneStepButton>
      {canBeApproved(scopes) ? (
        <TwoSteps
          label={t('connect.approve')}
          actions={[
            {
              name: 'approve',
              first: t('connect.approve'),
              keep: t('connect.keep'),
              confirm: t('connect.confirm'),
              question: t('connect.step'),
              onConfirm: () => decide(true, asked),
            },
          ]}
          armed={armed}
          onArm={setArmed}
          busy={isPending}
        />
      ) : (
        <Callout>{t('connect.unknownScope')}</Callout>
      )}
      <View role="status">{isPending && <Body>{t('connect.sending')}</Body>}</View>
      {refusal && <ErrorNote>{t('connect.notDecided', { reason: errText(refusal, t) })}</ErrorNote>}
    </>
  );
}
