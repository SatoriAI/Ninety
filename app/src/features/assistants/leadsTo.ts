/**
 * Whether the address of an answer is the one the request named, with the answer added to it. Any
 * other could send the browser, and the code in it, to somebody the person did not read about.
 */
export function leadsTo(redirectTo: string, redirectUri: string): boolean {
  return ['?', '&'].some((joint) => redirectTo.startsWith(redirectUri + joint));
}
