"""Offline synthetic project page; count metadata writes on an unchanged cache hit."""
import sys
import tempfile

sys.path.insert(0, 'deploy/workspace-egress/python-index')
import service


class Source:
    root = 'https://packages.local/simple/'
    allowed_hosts = {'packages.local'}
    calls = 0

    def fetch_page(self, url):
        self.calls += 1
        return ''.join(f'<a href="https://packages.local/files/x-{i}.tar.gz#sha256={i:064x}">x</a>'
                       for i in range(500)).encode(), url


with tempfile.TemporaryDirectory() as directory:
    cache = service.Cache(directory, 10485760)
    svc = service.IndexService(Source(), cache)
    old = cache._write_json
    for phase in ('cold', 'warm'):
        sizes = []

        def measure(path, value):
            old(path, value)
            if path == cache.urls_path:
                sizes.append(path.stat().st_size)

        cache._write_json = measure
        svc.simple_project('x')
        print(phase, 'fetches', svc.upstream.calls, 'rewrites', len(sizes), 'bytes', sum(sizes))
    assert not sizes, 'unchanged cached project rewrote URL metadata'
