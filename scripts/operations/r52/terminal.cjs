const fs = require('node:fs');
const WebSocket = require(process.env.R42_WS_MODULE);
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const expectedHost = 'coder.lab.apple1ab.site';
const target = new URL(input.url);
if (target.protocol !== 'wss:' || target.hostname !== expectedHost || target.port || target.username || target.password)
  throw new Error('Unexpected terminal origin');
const ws = new WebSocket(target, {
  headers: { Origin: 'https://' + expectedHost, Cookie: input.cookie },
  rejectUnauthorized: true,
  handshakeTimeout: 15000,
  lookup(host, options, callback) {
    if (host !== expectedHost) return callback(new Error('Unexpected DNS target'));
    if (options.all) return callback(null, [{ address: '192.168.1.206', family: 4 }]);
    return callback(null, '192.168.1.206', 4);
  }
});
let output = '';
const started = Date.now();
let opened = false, timedOut = false;
ws.on('open', () => { opened = true; });
const seconds = Number.isInteger(input.timeout) && input.timeout > 0 && input.timeout <= 300 ? input.timeout : 90
const timer = setTimeout(() => { timedOut = true; ws.terminate(); process.exitCode = 1; }, seconds * 1000);
ws.on('message', data => {
  output = (output + data.toString()).slice(-8192);
  const failure=output.match(/R53_ERROR_[a-z]+_[a-zA-Z]+/); if (failure) {console.error(failure[0]);clearTimeout(timer);process.exitCode=1;ws.terminate();return;}
  if (output.includes(input.marker)) {
    clearTimeout(timer);
    console.log(JSON.stringify({ pty_command_executed: true, home: input.home, tls_verified: true }));
    ws.terminate();
  }
});
ws.on('unexpected-response', (_, response) => {
  clearTimeout(timer);
  console.error('PTY HTTP', response.statusCode);
  response.resume();
  ws.terminate();
  process.exitCode = 1;
});
ws.on('error', error => {
  clearTimeout(timer);
  if (!output.includes(input.marker)) {
    console.error('PTY connection failed:', error.code || error.name);
    process.exitCode = 1;
  }
});
ws.on('close', code => {
  clearTimeout(timer);
  if (!output.includes(input.marker)) {
    // Counters only. Never log the URL, command, cookies or terminal contents.
    console.error('PTY closed before completion', { code, opened, timedOut, received: !!output, elapsedMs: Date.now() - started });
    process.exitCode = 1;
  }
});
