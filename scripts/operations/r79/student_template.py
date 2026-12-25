"""Turn the approved three-person R73 templates into owner-agnostic templates.

Only the authenticated helper can return a ready exchange for the current
workspace owner. Installing the local 'lab' launcher does not grant a GPU.
"""

import json
import re

HELPER = '/opt/lab/runtime/bin/lab-policy-helper-r50'
IDS = re.compile(r'contains\((\[[^\n]+?\]), data\.coder_workspace_owner\.current\.id\)')
HOME = (
    '            if [ "${local.gate_enabled && !local.template_preview '
    '&& local.posix_id != null && local.home_claim != null}" = "true" ]; then'
)
EXCHANGE = 'var.enable_exchange && local.gate_enabled && !local.template_preview'
READY = 'local.exchange_expected && try(local.gate.exchange_ready, "false") == "true"'


def render(original, pilots):
    def once(value, source):
        if source.count(value) != 1:
            raise ValueError('unexpected template input')
        return value

    matches = list(IDS.finditer(original))
    if len(matches) != 3 or len(set(pilots)) != 3:
        raise ValueError('unexpected pilot gates')
    for match in matches:
        ids = json.loads(match[1])
        if len(ids) != 3 or set(ids) != set(pilots):
            raise ValueError('unrecognized legacy scope')
    command = once('[' + matches[0][0] + ' ? "' + HELPER + '" : var.lab_policy_helper]', original)
    expected = once(
        'var.enable_exchange && ' + matches[1][0] + ' && local.gate_enabled && !local.template_preview',
        original,
    )
    cli = once('            if [ "${' + matches[2][0] + '}" = "true" ]; then', original)
    once(HOME, original)
    once(READY, original)
    once('local.exchange_expected && local.exchange_ready', original)
    launch = once('              mkdir -m 700 /tmp/lab-student-env/bin\n', original)
    if not original.index(HOME) < original.index(cli) < original.index(launch):
        raise ValueError('unexpected activation order')
    updated = original.replace(command, '["' + HELPER + '"]').replace(expected, EXCHANGE).replace(cli, HOME)
    if IDS.search(updated) or updated.count(HOME) != 2:
        raise ValueError('unhandled legacy check')
    return updated
