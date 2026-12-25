import { useState } from 'react';
import { View } from 'react-native';

import { errText } from '@/api/errors';
import { LostAnswerError } from '@/api/lostAnswer';
import { TwoSteps } from '@/components/TwoSteps';
import { Body, BulletList, ErrorNote, TextLink } from '@/components/ui';
import { t } from '@/i18n/t';

import { useDeleteAccount } from './useDeleteAccount';

/** The API asks for no confirmation, so the two steps are the confirmation. */
export function DeleteAccount() {
  const { deleteAccount, isPending, error } = useDeleteAccount();
  const [armed, setArmed] = useState<'delete' | null>(null);
  return (
    <>
      <BulletList
        items={[
          t('delete.what'),
          t('delete.routines'),
          t('delete.writing'),
          t('delete.access'),
          t('delete.new'),
          t('delete.log'),
        ]}
      />
      <TextLink href="/privacy">{t('delete.privacyLink')}</TextLink>
      <TwoSteps
        label={t('delete.delete')}
        actions={[
          {
            name: 'delete',
            first: t('delete.delete'),
            keep: t('delete.keep'),
            confirm: t('delete.confirm'),
            question: t('delete.step'),
            onConfirm: deleteAccount,
          },
        ]}
        armed={armed}
        onArm={setArmed}
        busy={isPending}
      />
      <View role="status">{isPending && <Body>{t('delete.deleting')}</Body>}</View>
      {error && <ErrorNote>{failureOf(error)}</ErrorNote>}
    </>
  );
}

function failureOf(error: Error): string {
  if (error instanceof LostAnswerError)
    return t(error.readAgain ? 'delete.lost' : 'delete.lostUnread');
  return t('delete.refused', { reason: errText(error, t) });
}
