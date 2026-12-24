import type { UseInfiniteQueryResult } from '@tanstack/react-query';
import type { ComponentType } from 'react';

import { errText } from '@/api/errors';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';

import { Body, Button, ErrorNote } from './ui';

type PagedListProps<T> = {
  /** The rows of every page read so far. */
  list: UseInfiniteQueryResult<T[]>;
  row: ComponentType<{ item: T }>;
  loading: string;
  empty: string;
  more: string;
};

export function PagedList<T extends { id: string }>({
  list,
  row: Row,
  loading,
  empty,
  more,
}: PagedListProps<T>) {
  const view = gate(list, (items) => items.length === 0);
  switch (view.state) {
    case 'loading':
      return <Body>{loading}</Body>;
    case 'error':
      return (
        <>
          <ErrorNote>{errText(view.error, t)}</ErrorNote>
          <Button onPress={() => void list.refetch()}>{t('list.tryAgain')}</Button>
        </>
      );
    case 'empty':
      return <Body>{empty}</Body>;
    case 'content':
      return (
        <>
          {view.data.map((item) => (
            <Row key={item.id} item={item} />
          ))}
          {list.hasNextPage && (
            <Button disabled={list.isFetchingNextPage} onPress={() => void list.fetchNextPage()}>
              {more}
            </Button>
          )}
          {list.isFetchNextPageError && <ErrorNote>{errText(list.error, t)}</ErrorNote>}
        </>
      );
  }
}
