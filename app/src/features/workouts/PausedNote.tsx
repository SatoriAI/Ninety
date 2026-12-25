import { useState } from 'react';

import { Body } from '@/components/ui';
import { t } from '@/i18n/t';

/**
 * A sentence that is always true, for somebody who has paused Ninety. Whether it is there is decided
 * once: it stands above the actions, and coming or going later would move them.
 */
export function PausedNote({ isPaused }: { isPaused: boolean }) {
  const [opened] = useState(isPaused);
  return opened && <Body>{t('workouts.paused')}</Body>;
}
