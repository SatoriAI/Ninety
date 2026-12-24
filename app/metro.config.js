const { request } = require('node:http');
const { join } = require('node:path');

const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);

// The router copies the address while it is imported, before any code of the app runs. The code that
// a sign-in returns with has to be out of the address by then, or the router writes it back. Only a
// polyfill runs that early.
config.serializer.polyfillModuleNames = [
  ...config.serializer.polyfillModuleNames,
  join(__dirname, 'src/features/sign-in/captureFragment.ts'),
];

// `npm start` forwards these to `make dev`, so the browser sees one origin, as in a deployment.
const API_PATHS = /^\/(api|stub|health)([/?]|$)/;
const { enhanceMiddleware } = config.server;
config.server.enhanceMiddleware = (metro, server) => {
  const next = enhanceMiddleware ? enhanceMiddleware(metro, server) : metro;
  return (req, res, done) => (API_PATHS.test(req.url) ? forward(req, res) : next(req, res, done));
};

function forward(req, res) {
  const { url: path, method, headers } = req;
  const toApi = request({ host: '127.0.0.1', port: 8810, path, method, headers }, (answer) => {
    res.writeHead(answer.statusCode, answer.headers);
    answer.pipe(res);
  });
  toApi.on('error', () => res.writeHead(502).end());
  req.pipe(toApi);
}

module.exports = config;
