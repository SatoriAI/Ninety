import { isSessionOfTheTab } from './session';

let isSuperseded = false;

/**
 * Whether this page may still act. The browser can show a page again as it was left, out of its
 * back/forward cache, with the session of that time in its memory and with whatever it was waiting
 * for. If the tab holds another session by now, or none, the page is loaded anew. Until then nobody
 * can see or press anything on it, and it stays superseded whatever the tab holds next.
 */
export function isPageOfTheTab(): boolean {
  isSuperseded ||= !isSessionOfTheTab();
  if (isSuperseded) loadAnew();
  return !isSuperseded;
}

function loadAnew(): void {
  if (typeof document === 'undefined') return;
  document.documentElement.style.visibility = 'hidden';
  window.location.reload();
}

/** Called once, when the app starts. A phone has no such cache. */
export function watchRestoredPages(): void {
  if (typeof document === 'undefined') return;
  const { style } = document.documentElement;
  // Before it sleeps, or it could be painted once before it is woken. This keeps the focus.
  window.addEventListener('pagehide', ({ persisted }) => {
    if (persisted) style.opacity = '0';
  });
  window.addEventListener('pageshow', ({ persisted }) => {
    if (persisted && isPageOfTheTab()) style.opacity = '';
  });
}
