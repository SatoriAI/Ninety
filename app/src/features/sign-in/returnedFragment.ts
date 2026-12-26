declare global {
  var ninetyReturnedFragment: string | undefined;
}

/**
 * What the browser came to this page with, from signing in or from an assistant. It is given once, so
 * nothing can send it again.
 */
export function takeReturnedFragment(): string {
  const fragment = globalThis.ninetyReturnedFragment ?? '';
  delete globalThis.ninetyReturnedFragment;
  return fragment;
}
