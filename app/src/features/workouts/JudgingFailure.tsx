import type { ComponentProps } from 'react';

import { waitingProposal } from '@/api/errors';
import { ErrorNote, TextLink } from '@/components/ui';
import { WriteFailure } from '@/features/changes/WriteFailure';
import { t } from '@/i18n/t';

import { ModeChangedError } from './workoutActions';

/** Why a workout was not judged or counted, and what the person can do. */
export function JudgingFailure({ error, ...lost }: ComponentProps<typeof WriteFailure>) {
  if (error instanceof ModeChangedError) return <ErrorNote>{t('judging.modeChanged')}</ErrorNote>;
  const holds = waitingProposal(error);
  return (
    <>
      <WriteFailure error={error} {...lost} />
      {holds && (
        <TextLink href={{ pathname: '/proposals/[id]', params: { id: holds } }}>
          {t('count.waitingLink')}
        </TextLink>
      )}
    </>
  );
}
