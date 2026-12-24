import type { UseQueryResult } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { ApiError, errText } from '@/api/errors';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';

import { Body, Button, ErrorNote, Heading } from './ui';

type OneRecordProps<T> = {
  record: UseQueryResult<T>;
  children: (data: T) => ReactNode;
  loading: string;
  notFound: string;
  notFoundHint: string;
};

/** What an ID in the address leads to. Somebody else's record is not found, like one never made. */
export function OneRecord<T>(props: OneRecordProps<T>) {
  const { record, children, loading, notFound, notFoundHint } = props;
  const view = gate(record);
  switch (view.state) {
    case 'loading':
      return <Body>{loading}</Body>;
    case 'error':
      if (view.error instanceof ApiError && view.error.status === 404)
        return (
          <>
            <Heading>{notFound}</Heading>
            <Body>{notFoundHint}</Body>
          </>
        );
      return (
        <>
          <ErrorNote>{errText(view.error, t)}</ErrorNote>
          <Button onPress={() => void record.refetch()}>{t('record.tryAgain')}</Button>
        </>
      );
    case 'content':
      return children(view.data);
  }
}
