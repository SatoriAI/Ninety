/**
 * Whether the address of an answer is the one the request named, with the answer added to it. Any
 * other could send the browser, and the code in it, to somebody the person did not read about. The
 * start alone does not say it: `https://a.test&@b.test/` leads to `b.test`.
 */
export function leadsTo(redirectTo: string, redirectUri: string): boolean {
  const joint = redirectUri.includes('?') ? '&' : '?';
  return redirectTo.startsWith(redirectUri + joint) && isSamePlace(redirectTo, redirectUri);
}

function isSamePlace(one: string, other: string): boolean {
  try {
    const [a, b] = [new URL(one), new URL(other)];
    return a.protocol === b.protocol && a.host === b.host;
  } catch {
    return false;
  }
}
