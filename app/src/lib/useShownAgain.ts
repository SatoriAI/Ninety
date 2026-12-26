import { useEffect, useEffectEvent } from 'react';

/**
 * Called when the browser shows this page again as it was left, out of its back/forward cache. The
 * page has slept meanwhile, so whatever it says can be old. A phone has no such cache.
 */
export function useShownAgain(onShownAgain: () => void): void {
  const tell = useEffectEvent(onShownAgain);
  useEffect(() => {
    if (typeof window === 'undefined' || !window.addEventListener) return;
    const listen = ({ persisted }: PageTransitionEvent) => {
      if (persisted) tell();
    };
    window.addEventListener('pageshow', listen);
    return () => window.removeEventListener('pageshow', listen);
  }, []);
}
