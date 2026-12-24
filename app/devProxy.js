const { request } = require('node:http');
const { pipeline } = require('node:stream');

// Where `make dev` listens.
const API = { host: '127.0.0.1', port: 8810 };
const API_PATHS = /^\/(api|stub|health)([/?]|$)/;
const LOOPBACK_PEER = /^(::ffff:)?127\.|^::1$/;
const LOOPBACK_HOST = /^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/i;

/** Middleware that sends the API's paths to the API and leaves every other one to `next`. */
function forwardToApi(next, api = API) {
  return (req, res, done) => {
    if (!API_PATHS.test(req.url)) return next(req, res, done);
    if (isFromThisMachine(req)) return forward(req, res, api);
    return res.writeHead(403).end('The API is forwarded to a browser on this machine only.\n');
  };
}

// Expo listens on every network interface, and the API behind it signs anybody in as anybody. The
// host is checked as well, because a tunnel or a rebound DNS name arrives from this machine.
function isFromThisMachine(req) {
  return LOOPBACK_PEER.test(req.socket.remoteAddress) && LOOPBACK_HOST.test(req.headers.host);
}

function forward(req, res, api) {
  const { url: path, method, headers } = req;
  const toApi = request({ ...api, path, method, headers }, (answer) => {
    res.writeHead(answer.statusCode, answer.headers);
    pipeline(answer, res, () => {});
  });
  // The API can fail with half of its answer sent, as when it reloads. Then only a cut is honest.
  toApi.on('error', () => (res.headersSent ? res.destroy() : res.writeHead(502).end()));
  req.pipe(toApi);
}

module.exports = { API, forwardToApi };
