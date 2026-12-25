import { View } from 'react-native';

import { Callout } from '@/components/ui';
import { t } from '@/i18n/t';
import { useShowWhenNew } from '@/lib/useShowWhenNew';

import { ChangeLink } from './ChangeLink';

/** Says that a change does not stand any more. When that happens here, the focus comes to it. */
export function UndoneNote({ undoneBy }: { undoneBy: string | null }) {
  const note = useShowWhenNew(undoneBy);
  if (undoneBy === null) return null;
  return (
    <>
      <View ref={note} tabIndex={-1}>
        <Callout>{t('change.undone')}</Callout>
      </View>
      <ChangeLink id={undoneBy} label="change.undoneBy" />
    </>
  );
}
