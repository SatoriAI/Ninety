const { join } = require('node:path');

const { getDefaultConfig } = require('expo/metro-config');

const { forwardToApi } = require('./devProxy');

const config = getDefaultConfig(__dirname);

// The router copies the address while it is imported, before any code of the app runs. The code that
// a sign-in returns with has to be out of the address by then, or the router writes it back. Only a
// polyfill runs that early.
config.serializer.polyfillModuleNames = [
  ...config.serializer.polyfillModuleNames,
  join(__dirname, 'src/features/sign-in/captureFragment.ts'),
];

// `npm start` forwards the API's paths to `make dev`, so the browser sees one origin, as in a
// deployment.
const { enhanceMiddleware } = config.server;
config.server.enhanceMiddleware = (metro, server) =>
  forwardToApi(enhanceMiddleware ? enhanceMiddleware(metro, server) : metro);

module.exports = config;
