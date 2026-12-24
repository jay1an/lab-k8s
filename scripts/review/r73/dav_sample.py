"""Run inside the isolated trial client. Nothing is read from an existing account."""
import base64
import hashlib
import http.client
import os
from pathlib import Path
import ssl
import statistics
import time


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def main():
    tls = ssl.create_default_context(cafile='/qa/ca')
    token = Path('/qa/test-auth').read_bytes()
    auth = 'Basic ' + base64.b64encode(b'qa:' + token).decode()
    versions = {'current': 8443, 'candidate': 8444}
    sample = os.urandom(32 * 1024 * 1024)
    checksum = hashlib.sha256(sample).digest()
    timings = {label: [] for label in versions}
    # Alternate order. Reuse each version's own TLS connection and target.
    connections = {}
    try:
        for label, port in versions.items():
            conn = connections[label] = http.client.HTTPSConnection('127.0.0.1', port, context=tls, timeout=30)
            conn.request('GET', '/healthz')
            response = conn.getresponse()
            require(response.status == 200, 'server not healthy')
            response.read()
        for turn in range(5):
            for label in (reversed(versions) if turn % 2 else versions):
                conn = connections[label]
                dest = '/qa/' + '1' * 32 + '/' + label + '.bin'
                start = time.monotonic()
                conn.request('PUT', dest, sample, {'Authorization': auth})
                result = conn.getresponse()
                result.read()
                duration = time.monotonic() - start
                require(result.status in (201, 204), 'PUT failed')
                if turn:
                    timings[label].append(duration)
                conn.request('GET', dest, headers={'Authorization': auth})
                result = conn.getresponse()
                require(result.status == 200 and hashlib.sha256(result.read()).digest() == checksum,
                        'readback mismatch')
        for label, values in timings.items():
            median = statistics.median(values)
            print(label, '32 MiB PUT ms', [round(x * 1000) for x in values],
                  'median ms', round(median * 1000), 'MiB/s', round(32 / median, 1))
        print('PASS ten writes and ten complete readbacks')
    finally:
        for conn in connections.values():
            conn.close()


if __name__ == '__main__':
    main()
