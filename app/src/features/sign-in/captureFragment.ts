// Runs before every module, as a script of its own: metro.config.js says why. It cannot import
// anything, so it leaves what it took in a global for `returnedFragment.ts`.
function hasFragment(): boolean {
  // The router opens a page with a trailing slash as well.
  return /^\/(sign-in\/return|connect)\/?$/.test(location.pathname) && location.hash !== '';
}

// A phone has no address.
if (typeof location !== 'undefined') {
  if (hasFragment()) {
    globalThis.ninetyReturnedFragment = location.hash;
    history.replaceState(history.state, '', location.pathname);
  }
  // An address put into the bar of a page that is open loads nothing by itself.
  addEventListener('popstate', () => {
    if (hasFragment()) location.reload();
  });
}
