import { errText } from '@/api/errors';
import { Button, ErrorNote } from '@/components/ui';
import { t } from '@/i18n/t';

import { useStartSignIn } from './useSignIn';

export function ContinueWithHevy() {
  const start = useStartSignIn();
  return (
    <>
      <Button disabled={start.isPending} onPress={() => start.mutate()}>
        {t('signIn.continue')}
      </Button>
      {start.error && <ErrorNote>{errText(start.error, t)}</ErrorNote>}
    </>
  );
}
