const fs = require('node:fs');
const crypto = require('node:crypto');
const WebSocket = require('/home/jay1an/coder/development/web/lab-portal/node_modules/ws');

const base = 'https://coder-candidate.lab.internal';
const ca = fs.readFileSync(process.env.R22_CA_FILE);
const marker = 'R22K_WEBPTY_' + crypto.randomBytes(8).toString('hex');
const url = new URL('/api/v2/workspaceagents/' + process.env.R22_AGENT_ID + '/pty', base);
url.protocol = 'wss:';
url.search = new URLSearchParams({reconnect: crypto.randomUUID(), client_session_id: crypto.randomUUID(),
  height: '24', width: '80', command: `printf '${marker}\\n'; id -u`}).toString();

function check(cookie, deny) {
  return new Promise((resolve, reject) => {
    let settled = false;
    let output = '';
    const ws = new WebSocket(url, {ca, rejectUnauthorized: true, handshakeTimeout: 8000,
      headers: {Origin: base, Cookie: 'coder_session_token=' + cookie}});
    const timer = setTimeout(() => finish(new Error('terminal check timed out')), 15000);
    function finish(error, value) {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      ws.terminate();
      error ? reject(error) : resolve(value);
    }
    ws.on('unexpected-response', (_, res) => {
      res.resume();
      if (deny && [401, 403, 404].includes(res.statusCode)) finish(null, {status: res.statusCode});
      else finish(new Error('unexpected terminal HTTP status ' + res.statusCode));
    });
    ws.on('message', data => {
      if (deny) return finish(new Error('another user received terminal data'));
      output += data.toString();
      if (output.includes(marker) && /(^|[\r\n])31011([\r\n]|$)/.test(output)) {
        finish(null, {marker_received: true, uid: 31011});
      }
    });
    ws.on('open', () => { if (deny) finish(new Error('another user opened the terminal')); });
    ws.on('error', error => finish(new Error('terminal socket failed: ' + error.message)));
  });
}

(async () => {
  const owner = await check(process.env.R22_OWNER_COOKIE, false);
  const other = await check(process.env.R22_OTHER_COOKIE, true);
  process.stdout.write(JSON.stringify({owner_webpty: owner, other_user_denied: other.status}) + '\n');
})().catch(error => { process.stderr.write(error.message + '\n'); process.exitCode = 1; });
