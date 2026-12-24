import { useQuery } from '@tanstack/react-query';
import type { ComponentType, ReactNode } from 'react';

import { errText } from '@/api/errors';
import { programsQuery } from '@/api/queries';
import { Body, BulletList, Button, ErrorNote, SectionHeading } from '@/components/ui';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';

import type { Offer } from './draft';
import { weekName } from './weekName';

/** Every program on offer, each with the form that is given it. */
export function Programs({ form: Form }: { form: ComponentType<{ offer: Offer }> }) {
  const programs = useQuery(programsQuery());
  const view = gate(programs, ({ items }) => items.length === 0);
  switch (view.state) {
    case 'loading':
      return <Body>{t('preview.loading')}</Body>;
    case 'error':
      return (
        <>
          <ErrorNote>{errText(view.error, t)}</ErrorNote>
          <Button onPress={() => void programs.refetch()}>{t('preview.tryAgain')}</Button>
        </>
      );
    case 'empty':
      return <Body>{t('preview.noPrograms')}</Body>;
    case 'content':
      return view.data.items.map((offer) => (
        <Program key={offer.program} offer={offer}>
          <Form offer={offer} />
        </Program>
      ));
  }
}

function Program({ offer, children }: { offer: Offer; children: ReactNode }) {
  return (
    <>
      <SectionHeading>{slugName('program', offer.program)}</SectionHeading>
      <BulletList
        items={[
          t('preview.offer.routines', { names: offer.sessions.map(({ name }) => name).join(', ') }),
          t('preview.offer.weeks', { names: offer.weeks.map(weekName).join(', ') }),
        ]}
      />
      {children}
    </>
  );
}
