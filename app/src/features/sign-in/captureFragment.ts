// Runs before every module, as a script of its own: metro.config.js says why. It cannot import
// anything, so it leaves what it took in a global for `returnedFragment.ts`. A phone has no address.
if (typeof location !== 'undefined' && location.pathname === '/sign-in/return' && location.hash) {
  globalThis.ninetyReturnedFragment = location.hash;
  history.replaceState(history.state, '', location.pathname);
}
