"""Storage formats for immutable portal releases. The manifest always covers decoded bytes."""
import base64
import gzip
from pathlib import Path
import zlib

from portal_mounts import ENTRY, FILENAME, PREFIX, SERVER_DIGEST, SERVER_MAP, is_map
from release_bundle import require, sha

SERVER_FILE = Path(__file__).resolve().parents[2] / 'deploy/lab-portal-candidate/nginx.conf'
LIMIT = 1024 * 1024


def server():
    data = SERVER_FILE.read_bytes()
    require(sha(data) == SERVER_DIGEST, 'unreviewed portal server configuration')
    return {'nginx.conf': data.decode()}


def encode(name, data):
    require(is_map(name), 'invalid portal object')
    if not name.startswith(PREFIX):
        return {'data': data}
    require(set(ENTRY) <= data.keys() and sum(len(x.encode()) for x in data.values()) < LIMIT,
            'invalid portal release size or entries')
    binary = {}
    for key, text in data.items():
        if key in ENTRY:
            continue
        require(FILENAME.fullmatch(key), 'unsupported portal file')
        body = gzip.compress(text.encode(), compresslevel=9, mtime=0)
        binary[key] = base64.b64encode(body).decode('ascii')
    return {'data': {key: data[key] for key in ENTRY}, **({'binaryData': binary} if binary else {})}


def decode_one(data, remaining):
    require(0 < remaining <= LIMIT and len(data) <= LIMIT, 'portal object too large')
    stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        raw = stream.decompress(data, remaining + 1)
    except zlib.error as exc:
        raise RuntimeError('invalid portal gzip stream') from exc
    require(stream.eof and not stream.unused_data and not stream.unconsumed_tail
            and len(raw) <= remaining, 'invalid portal gzip length or trailer')
    return raw


def decode(obj, namespace, name):
    meta = obj['metadata']
    require(obj.get('immutable') is True and not meta.get('deletionTimestamp')
            and meta['namespace'] == namespace and meta['name'] == name and is_map(name), 'config map drift')
    result = obj['data'].copy()
    binary = obj.get('binaryData') or {}
    if not name.startswith(PREFIX):
        require(not binary, 'unexpected binary data')
        if name == SERVER_MAP:
            require(result == server(), 'portal server configuration changed')
        return result
    require(set(result) == set(ENTRY), 'compressed entries changed')
    left = LIMIT - sum(len(x.encode()) for x in result.values())
    require(left > 0, 'portal entries too large')
    for key, value in binary.items():
        require(FILENAME.fullmatch(key), 'unexpected compressed filename')
        raw = decode_one(base64.b64decode(value, validate=True), left)
        result[key] = raw.decode('utf-8')
        left -= len(raw)
    return result
