"""Requests sent only to the loopback stack. Keep message bodies out of failures."""

import json
import urllib.error
import urllib.request

from .openapi import validate
from .services import CLIENT, get


def read(stack, profile, path, group, template=None):
    status, body = get(stack.base + path, profile)
    if status != 200:
        raise AssertionError(f'{path} returned HTTP {status}')
    return validate(group, template or path.partition('?')[0], body, method='get')


def send(stack, profile, path, body, key):
    headers = {'Coder-Session-Token': profile, 'Content-Type': 'application/json'}
    if key:
        headers['Idempotency-Key'] = key
    payload = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(stack.base + path, payload, headers, method='POST')
    try:
        response = CLIENT.open(request, timeout=5)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response), response.headers


def post(stack, profile, path, contract, template, status, body=None, key=None):
    actual, data, _ = send(stack, profile, path, body, key)
    if actual != status:
        raise AssertionError(f'{path}: expected HTTP {status}, got {actual}')
    return validate(contract, template, data, method='post', status=actual)
