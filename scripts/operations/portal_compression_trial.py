"""Serve a proposed set from tmpfs with the exact portal image. No release writes."""
import gzip
import io
import json
import tarfile

from portal_assets import IMAGE
import portal_encoding
from portal_mounts import ENTRY
from recovery02 import exercise, kube, runtime
from release_bundle import require, sha


# curl does not decode an explicitly supplied Accept-Encoding header. Check
# response semantics and decompressed bytes independently for both clients.
CHECK = r'''
$expect = json_decode(stream_get_contents(STDIN), true, flags: JSON_THROW_ON_ERROR);
$errors = [];
$counts = [];
foreach ($expect as $path => $rule) {
    [$status, $digest, $type] = $rule;
    foreach (['identity', 'gzip'] as $accept) {
        $c = curl_init('http://127.0.0.1:8080/'.$path);
        curl_setopt_array($c, [
            CURLOPT_RETURNTRANSFER=>true, CURLOPT_HEADER=>true, CURLOPT_TIMEOUT=>4, CURLOPT_PROXY=>'',
            CURLOPT_HTTPHEADER=>['Accept-Encoding: '.$accept]
        ]);
        $reply = curl_exec($c);
        $n = curl_getinfo($c, CURLINFO_HEADER_SIZE);
        $headers = strtolower(substr($reply, 0, $n));
        $body = substr($reply, $n);
        $code = curl_getinfo($c, CURLINFO_RESPONSE_CODE);
        $zipped = str_contains($headers, 'content-encoding: gzip');
        if ($zipped) $body = @gzdecode($body);
        $asset = str_starts_with($path,'lab/assets/') && $status===200;
        $ok = $code === $status && ($digest === null || hash('sha256', $body)===$digest)
            && (!$type || str_contains($headers, 'content-type: '.$type))
            && (!$zipped || $accept === 'gzip')
            && (!$asset || (str_contains($headers, 'immutable') && str_contains($headers, 'nosniff')))
            && (!$asset || $accept !== 'gzip' || !$expectAll || $zipped);
        if (!$ok && count($errors)<3) $errors[] = [$path,$accept,$code,strlen($body),$zipped];
        $key = $zipped ? 'gzip' : 'plain';
        $counts[$key]=($counts[$key]??0)+1;
    }
}
echo json_encode([$counts,$errors]);
'''


def tree(plan, bundles):
    """Match the exact filenames and bytes projected into the nginx document root."""
    expected = {}
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w') as tar:
        def add(name, text, packed=False, mime=None):
            original = text.encode()
            raw = gzip.compress(original, mtime=0) if packed else original
            item = tarfile.TarInfo('html/' + name + ('.gz' if packed else ''))
            item.size = len(raw)
            tar.addfile(item, io.BytesIO(raw))
            if name != 'index.html':
                expected['lab/' + name] = [200, sha(original), mime]

        active = bundles[plan.active]
        for key in ENTRY:
            add(key, active[key])
        add('identity-config.json', json.dumps(runtime.IDENTITY))
        for filename, origin in plan.assets.items():
            mime = 'text/css' if filename.endswith('.css') else 'application/javascript'
            add('assets/' + filename, bundles[origin][filename], origin in plan.compressed, mime)
    for route in ('lab/', 'lab/workspaces/new', 'lab/training/new'):
        expected[route] = [200, sha(active['index.html'].encode()), 'text/html']
    for path in ('lab/assets/missing-aaaaaaaa.js', 'lab/assets/' + next(iter(plan.assets)) + '.gz',
                 'lab/assets/', 'lab/assets/file.js.map', 'index.html'):
        expected[path] = [404, None, None]
    return data.getvalue(), expected


def check(plans, bundles):
    """Test the first mixed release and the final compressed release."""
    pod = exercise.spec(database=False)
    runtime.sidecar(pod, 'portal', IMAGE, 101, 'exec sleep 1200', scratch=85)
    runtime.sidecar(pod, 'browser', runtime.CLOUD_IMAGES['app'], 99, 'exec sleep 1200')
    with exercise.start(pod) as ex:
        runtime.verify_images(ex)
        runtime.launch(ex, 'portal')
        runtime.launch(ex, 'browser')
        # Serve each layout in sequence, without a route or external listener.
        server = portal_encoding.server()['nginx.conf'].replace('listen 8080;', 'listen 127.0.0.1:8080;')
        require('listen 127.0.0.1:8080;' in server, 'unrecognised nginx listener')
        runtime.write(ex, 'portal', 'nginx.conf', server.encode())
        for plan in plans:
            tar, expected = tree(plan, bundles)
            ex.execute('portal', 'sh', '-ec', '''
                cd /tmp
                test ! -e html
                tar -xf -
                nginx -p /tmp/ -c /tmp/nginx.conf </dev/null >/tmp/nginx.log 2>&1
            ''', data=tar, timeout=70)
            full = plan.compressed == plan.releases
            reply = ex.execute('browser', 'php', '-r', '$expectAll=' + str(full).lower() + ';\n' + CHECK,
                               data=json.dumps(expected).encode(), timeout=75)
            counts, errors = json.loads(reply)
            require(not errors and sum(counts.values()) == 2 * len(expected), 'portal response mismatch ' + str(errors))
            ex.execute('portal', 'sh', '-ec', '''
                cd /tmp
                nginx -p /tmp/ -c /tmp/nginx.conf -s quit
                for n in $(seq 1 20); do test ! -e nginx.pid && break; sleep 0.2; done
                test ! -e nginx.pid
                rm -r html
            ''')
            print('PASS isolated nginx', len(plan.compressed), 'compressed releases, responses', counts, flush=True)
