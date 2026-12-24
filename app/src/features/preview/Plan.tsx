import { useEffect, useRef, type ComponentRef } from 'react';
import { View } from 'react-native';

import type { components } from '@/api/schema';
import { useSignedIn } from '@/api/useSignedIn';
import { Body } from '@/components/ui';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { t } from '@/i18n/t';
import { showAtTop } from '@/lib/showAtTop';

import { Cards, RoutineCard } from './RoutineCards';

type PlanProps = {
  plan: components['schemas']['ProgramPreview'] | undefined;
  pending: boolean;
  failed: boolean;
  /** Whether the plan was asked for with a button, which leads the person to it. */
  leads: boolean;
};

export function Plan({ plan, pending, failed, leads }: PlanProps) {
  const signedIn = useSignedIn();
  const status = useRef<ComponentRef<typeof View>>(null);
  const focused = plan !== undefined && leads;
  useEffect(() => {
    if (plan && leads) showAtTop(status.current);
  }, [plan, leads]);
  if (failed) return null;
  return (
    <>
      {/* Focused, a screen reader reads it already. Live as well, it would be read twice. */}
      <View ref={status} role={focused ? undefined : 'status'} tabIndex={-1}>
        <Body>
          {t(pending ? 'preview.planning' : plan ? 'preview.planned' : 'preview.nothing')}
        </Body>
      </View>
      {plan && (
        <>
          <Cards>
            {plan.routines.map((routine) => (
              <RoutineCard key={routine.session} routine={routine} />
            ))}
          </Cards>
          {!signedIn && <ContinueWithHevy label={t('preview.signIn')} />}
        </>
      )}
    </>
  );
}
