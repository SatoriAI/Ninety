import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { View } from 'react-native';

import { Callout } from '@/components/ui';
import { t } from '@/i18n/t';
import { showAtTop } from '@/lib/showAtTop';

import { ChangeLink } from './ChangeLink';

/** Says that a change does not stand any more. When that happens here, the focus comes to it. */
export function UndoneNote({ undoneBy }: { undoneBy: string | null }) {
  const note = useRef<ComponentRef<typeof View>>(null);
  const [opened] = useState(undoneBy);
  const isNew = undoneBy !== opened;
  useEffect(() => {
    if (isNew) showAtTop(note.current);
  }, [isNew]);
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
