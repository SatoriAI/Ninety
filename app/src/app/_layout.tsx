import { QueryClientProvider } from '@tanstack/react-query';
import { Slot } from 'expo-router';
import { useState } from 'react';

import { createQueryClient } from '@/api/queryClient';
import { watchRestoredPages } from '@/api/restoredPages';
import { rememberPresses } from '@/lib/recentPresses';

rememberPresses();
watchRestoredPages();

export default function RootLayout() {
  const [queryClient] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <Slot />
    </QueryClientProvider>
  );
}
