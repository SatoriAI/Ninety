import { Redirect, Slot } from 'expo-router';

import { useSignedIn } from '@/api/useSignedIn';

/** The one guard: every screen in this group needs a session. */
export default function SignedInLayout() {
  return useSignedIn() ? <Slot /> : <Redirect href="/sign-in" />;
}
