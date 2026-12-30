"""Serve a proposed set from tmpfs with the exact portal image. No release writes."""
import json

from portal_assets import IMAGE
from portal_mounts import ENTRY
from recovery02 import edge, exercise, runtime, visitor
from release_bundle import require, sha


# curl does not decode an explicitly supplied Accept-Encoding header. Check
# response semantics and decompressed bytes independently for both clients.
CHECK = r'''
[$host, $expect, $packed] = json_decode(stream_get_contents(STDIN), true, flags: JSON_THROW_ON_ERROR);
$errors = [];
$counts = [];
foreach ($expect as $path => $rule) {
    [$status, $digest, $type] = $rule;
    foreach (['identity', 'gzip'] as $accept) {
        $c = curl_init('https://'.$host.'/'.$path);
        curl_setopt_array($c, [
            CURLOPT_RETURNTRANSFER=>true, CURLOPT_HEADER=>true, CURLOPT_TIMEOUT=>4, CURLOPT_PROXY=>'',
            CURLOPT_CAINFO=>'/tmp/ca.pem', CURLOPT_RESOLVE=>[$host.':443:127.0.0.1'],
            CURLOPT_SSL_VERIFYPEER=>true, CURLOPT_SSL_VERIFYHOST=>2,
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
            && str_contains($headers, 'via: 1.1 caddy')
            && (!isset($packed[$path]) || ($accept !== 'gzip' || $zipped)
                && str_contains($headers, 'vary: accept-encoding'));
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
    active = bundles[plan.active]
    files = {key: active[key] for key in ENTRY}
    expected['lab/build-metadata.json'] = [200, sha(files['build-metadata.json'].encode()), 'application/json']
    expected['lab/identity-config.json'] = [200, sha(json.dumps(runtime.IDENTITY).encode()), 'application/json']
    compressed = set()
    for filename, origin in plan.assets.items():
        path = 'assets/' + filename
        files[path] = bundles[origin][filename]
        mime = 'text/css' if filename.endswith('.css') else 'application/javascript'
        expected['lab/' + path] = [200, sha(files[path].encode()), mime]
        if origin in plan.compressed:
            compressed.add(path)
    for route in ('lab/', 'lab/workspaces/new', 'lab/training/new'):
        expected[route] = [200, sha(active['index.html'].encode()), 'text/html']
    for path in ('lab/assets/missing-aaaaaaaa.js', 'lab/assets/' + next(iter(plan.assets)) + '.gz',
                 'lab/assets/', 'lab/assets/file.js.map', 'index.html'):
        expected[path] = [404, None, None]
    data = runtime.portal_archive(files, compressed=compressed)
    return data, expected, {'lab/' + path: True for path in compressed}


def check(plans, bundles):
    """Test the first mixed release and the final compressed release."""
    pod = exercise.spec(database=False)
    runtime.local_addresses(pod)
    runtime.gateway(pod)
    runtime.sidecar(pod, 'portal', IMAGE, 101, 'exec sleep 1200', scratch=85)
    runtime.sidecar(pod, 'browser', runtime.CLOUD_IMAGES['app'], 99, 'exec sleep 1200')
    with exercise.start(pod) as ex:
        runtime.verify_images(ex)
        runtime.launch(ex, 'portal')
        edge.gateway(ex, runtime.caddy_binary(), portal_only=True)
        runtime.write(ex, 'portal', 'nginx.conf', edge.nginx())
        for plan in plans:
            tar, expected, packed = tree(plan, bundles)
            ex.execute('portal', 'sh', '-ec', '''
                cd /tmp
                test ! -e html
                tar -xf -
                nginx -p /tmp/ -c /tmp/nginx.conf </dev/null >/tmp/nginx.log 2>&1
            ''', data=tar, timeout=70)
            visitor.Browser(ex).wait('portal', visitor.PORTAL + '/lab/')
            reply = ex.execute('browser', 'php', '-r', CHECK,
                               data=json.dumps([runtime.CODER, expected, packed]).encode(), timeout=75)
            counts, errors = json.loads(reply)
            require(not errors and sum(counts.values()) == 2 * len(expected), 'portal response mismatch ' + str(errors))
            ex.execute('portal', 'sh', '-ec', '''
                cd /tmp
                nginx -p /tmp/ -c /tmp/nginx.conf -s quit
                for n in $(seq 1 20); do test ! -e nginx.pid && break; sleep 0.2; done
                test ! -e nginx.pid
                rm -r html
            ''')
            print('PASS isolated Caddy and nginx', len(plan.compressed), 'compressed releases, responses', counts, flush=True)
