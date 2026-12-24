// Runs before every module, as a script of its own: metro.config.js says why. It cannot import
// anything, so it leaves what it took in a global for `returnedFragment.ts`. A phone has no address.
if (
  typeof location !== 'undefined' &&
  // The router opens the return page with a trailing slash as well.
  /^\/sign-in\/return\/?$/.test(location.pathname) &&
  location.hash
) {
  globalThis.ninetyReturnedFragment = location.hash;
  history.replaceState(history.state, '', location.pathname);
}
