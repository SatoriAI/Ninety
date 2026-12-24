import { useQuery } from '@tanstack/react-query';
import { StyleSheet, View } from 'react-native';

import { errText } from '@/api/errors';
import { programsQuery } from '@/api/queries';
import {
  Body,
  BulletList,
  Button,
  ErrorNote,
  Heading,
  Screen,
  SectionHeading,
  TextLink,
} from '@/components/ui';
import { spacing } from '@/components/tokens';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';

import type { Offer } from './draft';
import { PreviewForm } from './PreviewForm';
import { weekName } from './weekName';

export function PreviewScreen() {
  return (
    <Screen>
      <View style={styles.page}>
        <Heading>{t('preview.heading')}</Heading>
        <Body>{t('preview.intro')}</Body>
        <Programs />
        <TextLink href="/">{t('preview.homeLink')}</TextLink>
      </View>
    </Screen>
  );
}

function Programs() {
  const programs = useQuery(programsQuery());
  const view = gate(programs, ({ items }) => items.length === 0);
  switch (view.state) {
    case 'loading':
      return <Body>{t('preview.loading')}</Body>;
    case 'error':
      return (
        <>
          <ErrorNote>{errText(view.error, t)}</ErrorNote>
          <Button disabled={programs.isFetching} onPress={() => void programs.refetch()}>
            {t('preview.tryAgain')}
          </Button>
        </>
      );
    case 'empty':
      return <Body>{t('preview.noPrograms')}</Body>;
    case 'content':
      return view.data.items.map((offer) => <Program key={offer.program} offer={offer} />);
  }
}

function Program({ offer }: { offer: Offer }) {
  return (
    <>
      <SectionHeading>{slugName('program', offer.program)}</SectionHeading>
      <BulletList
        items={[
          t('preview.offer.routines', { names: offer.sessions.map(({ name }) => name).join(', ') }),
          t('preview.offer.weeks', { names: offer.weeks.map(weekName).join(', ') }),
          t('preview.offer.supplementals', {
            names: offer.supplementals.map((slug) => slugName('supplemental', slug)).join(', '),
          }),
        ]}
      />
      <PreviewForm offer={offer} />
    </>
  );
}

const styles = StyleSheet.create({
  // Lines longer than this are hard to read, and the cards still stand side by side.
  page: { alignSelf: 'center', gap: spacing.row, maxWidth: 960, width: '100%' },
});
