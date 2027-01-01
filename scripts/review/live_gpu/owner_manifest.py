"""Send verified QA manifests to an ordinary, temporary QA CPU workspace."""

import hashlib
import json
from pathlib import Path
import secrets

from qa_dav import require


def owner_sweep(terminal, client, trees, again):
    """Keep PTY requests short. Only the non-executable manifest travels in chunks."""
    content = json.dumps(trees, sort_keys=True, separators=(',', ':'))
    digest = hashlib.sha256(content.encode()).hexdigest()
    tmp = '/tmp/qa-sweep-' + secrets.token_hex(16)
    pieces = [content[i : i + 2800] for i in range(0, len(content), 2800)]
    for number, piece in enumerate(pieces):
        terminal(
            client,
            f"""
if os.getuid() != 31101:
    raise RuntimeError('unexpected account')
dest = Path({tmp!r})
if {number} == 0:
    dest.mkdir(mode=0o700)
with (dest / '{number}').open('x') as part:
    part.write({piece!r})
""",
        )
    source = Path(__file__).with_name('owner_cleanup.py').read_text()
    terminal(
        client,
        source
        + f"""
dest = Path({tmp!r})
parts = [dest / str(i) for i in range({len(pieces)})]
raw = b''.join(part.read_bytes() for part in parts)
if hashlib.sha256(raw).hexdigest() != {digest!r}:
    raise ValueError('manifest changed')
for part in parts:
    part.unlink()
dest.rmdir()
remove_exact(json.loads(raw), resume={again!r})
""",
        timeout=150,
    )


def remove_verified(trees, *, again=False):
    """Let the ordinary workspace retirement checks finish even on a mismatch."""
    from r76 import workspace

    errors = []

    def sweep(client, env):
        try:
            require(env == 'cpu', 'expected temporary QA CPU workspace')
            owner_sweep(workspace.web.trials().t.terminal, client, trees, again)
            print('PASS exact test manifests checked and removed by owner')
        except (Exception, SystemExit) as exc:
            errors.append(exc)

    workspace.trial(sweep)
    if errors:
        raise errors[0]
