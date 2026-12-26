import { errText } from '@/api/errors';
import { Button, ErrorNote } from '@/components/ui';
import { t } from '@/i18n/t';

import { useStartSignIn } from './useSignIn';

type ContinueWithHevyProps = {
  label?: string;
  /** Called with the press, before the browser goes. */
  onStart?: () => void;
};

export function ContinueWithHevy(props: ContinueWithHevyProps) {
  const { label = t('signIn.continue'), onStart } = props;
  const start = useStartSignIn();
  return (
    <>
      <Button
        disabled={start.isPending}
        onPress={() => {
          onStart?.();
          start.mutate();
        }}
      >
        {label}
      </Button>
      {start.error && <ErrorNote>{errText(start.error, t)}</ErrorNote>}
    </>
  );
}
