import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { errText } from '@/api/errors';
import { assistantRequestQuery } from '@/api/queries';
import { useSignedIn } from '@/api/useSignedIn';
import { FocusedHeading } from '@/components/FocusedHeading';
import { Body, Button, ErrorNote, Heading, Screen, TextLink } from '@/components/ui';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';

import { AssistantRequest } from './AssistantRequest';
import { arriveWithRequest, forgetRequest } from './keptRequest';
import { isGone, useDecision, type Decision, type Outcome } from './useDecision';

/** Where the authorization endpoint sends the browser, signed in or not. */
export function ConnectScreen() {
  return (
    <Screen>
      <Stage />
    </Screen>
  );
}

function Stage() {
  const [request] = useState(arriveWithRequest);
  const isSignedIn = useSignedIn();
  const decision = useDecision();
  // What was decided comes first: nothing that is read later may stand in its place.
  if (decision.outcome) return <Decided outcome={decision.outcome} host={decision.host} />;
  if (!request) return <Decided outcome="gone" host="" />;
  if (!isSignedIn) {
    return (
      <>
        <Heading>{t('connect.heading')}</Heading>
        <Body>{t('connect.signInFirst')}</Body>
        <ContinueWithHevy />
        <TextLink href="/privacy">{t('connect.privacyLink')}</TextLink>
      </>
    );
  }
  return <Asked request={request} decision={decision} />;
}

function Asked({ request, decision }: { request: string; decision: Decision }) {
  const query = useQuery(assistantRequestQuery(request));
  // While it is being decided the API may know it no more, and that says nothing about the decision.
  const hasGone = !decision.isPending && isGone(query.error);
  useEffect(() => {
    if (hasGone) forgetRequest();
  }, [hasGone]);
  if (hasGone) return <Decided outcome="gone" host="" />;

  const view = gate(query);
  switch (view.state) {
    case 'loading':
      return <Body>{t('connect.loading')}</Body>;
    case 'error':
      return (
        <>
          <ErrorNote>{errText(view.error, t)}</ErrorNote>
          <Button onPress={() => void query.refetch()}>{t('record.tryAgain')}</Button>
        </>
      );
    case 'content':
      return <AssistantRequest asked={view.data} decision={decision} />;
  }
}

/** The request is not here any more, and this says what became of it. */
function Decided({ outcome, host }: { outcome: Outcome; host: string }) {
  const isLeaving = outcome === 'approved' || outcome === 'refused';
  return (
    <>
      <FocusedHeading key={outcome}>{t(`connect.${outcome}Heading`)}</FocusedHeading>
      <Body>{t(`connect.${outcome}`, { host })}</Body>
      {outcome === 'lost' && (
        <TextLink href="/settings/assistants">{t('connect.listLink')}</TextLink>
      )}
      {/* The browser is on its way elsewhere, and a press that is left over must not stop it. */}
      {!isLeaving && <TextLink href="/">{t('connect.homeLink')}</TextLink>}
    </>
  );
}
