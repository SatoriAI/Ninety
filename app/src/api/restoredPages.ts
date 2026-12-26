import { isSessionOfTheTab } from './session';

/**
 * Called once, when the app starts. The browser can show a page again as it was left, out of its
 * back/forward cache, with the session of that time in its memory. If the tab holds another one by
 * now, or none, the page is loaded anew, and until then nobody can see or press anything on it. A
 * phone has no such cache.
 */
export function watchRestoredPages(): void {
  if (typeof document === 'undefined') return;
  const { style } = document.documentElement;
  let isAsleep = false;

  function wake(event: Event) {
    // The page also becomes hidden after it went to sleep.
    if (!isAsleep || document.visibilityState === 'hidden') return;
    if (isSessionOfTheTab()) {
      isAsleep = false;
      style.opacity = '';
      return;
    }
    style.visibility = 'hidden';
    // Whoever reads again now would do it with the old session.
    event.stopImmediatePropagation();
    window.location.reload();
  }

  // Before it sleeps, or it could be painted once before it is woken. This keeps the focus.
  window.addEventListener('pagehide', ({ persisted }) => {
    isAsleep = persisted;
    if (persisted) style.opacity = '0';
  });
  // It is said to be visible before it is said to be shown, and either is enough to read again.
  window.addEventListener('visibilitychange', wake, true);
  window.addEventListener('pageshow', wake, true);
}
