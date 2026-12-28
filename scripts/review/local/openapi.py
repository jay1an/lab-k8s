"""Check isolated HTTP messages using the portal's OpenAPI generation index."""

from functools import lru_cache
import json

from jsonschema import Draft202012Validator, FormatChecker
import yaml

from .isolated import ROOT

CONTRACTS = ROOT / 'contracts'


@lru_cache
def document(key):
    index = json.loads((CONTRACTS / 'portal-apis.json').read_text())
    return yaml.safe_load((CONTRACTS / index[key]['document']).read_text())


@lru_cache
def checker(key, name, method, status):
    contract = document(key)
    if method:
        response = contract['paths'][name][method]['responses'][str(status)]
        if '$ref' in response:
            prefix = '#/components/responses/'
            ref = response['$ref']
            if not ref.startswith(prefix):
                raise ValueError(f'Expected a local response at {name} {status}')
            response = contract['components']['responses'][ref.removeprefix(prefix)]
        schema = response['content']['application/json']['schema']
    else:
        schema = {'$ref': '#/components/schemas/' + name}
    # Only local schemas. There is no external resolver or HTTP dependency.
    root = {'components': contract['components'], **schema}
    return Draft202012Validator(root, format_checker=FormatChecker())


def validate(key, name, body, *, method=None, status=200):
    # Report the field and rule only. Temporary account inputs include passwords.
    error = next(checker(key, name, method, status).iter_errors(body), None)
    if error:
        location = '.'.join(map(str, error.absolute_path)) or '<root>'
        raise AssertionError(f'{key}.{name} {location} failed {error.validator}')
    return body
