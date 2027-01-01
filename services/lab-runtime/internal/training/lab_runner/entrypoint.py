"""Check script syntax in a bounded interpreter without executing user code."""

import hashlib
import re
import subprocess
import sys

from .paths import Reject, child_file, regular

# Check syntax in the training interpreter without executing project code,
# importing it or trusting its encoding modules. A malformed source cannot
# exhaust the copier. Never forward compiler output, paths or source lines.
CHECK_ENTRY = """
import ast, hashlib, resource, sys
resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20))
source = sys.stdin.buffer.read()
try:
    tree = compile(source, '<entry>', 'exec', ast.PyCF_ONLY_AST, dont_inherit=True)
    if not tree.body:
        print('empty')
    else:
        compile(tree, '<entry>', 'exec', dont_inherit=True)
        print(hashlib.sha256(source).hexdigest())
except (SyntaxError, ValueError) as exc:
    print('syntax', getattr(exc, 'lineno', 0) or 0)
"""


def check_script(project, script, *, expected=None):
    try:
        with child_file(project, script) as entry:
            regular(entry.fileno())
            if expected is not None:
                if hashlib.file_digest(entry, 'sha256').hexdigest() != expected:
                    raise Reject('project_changed')
                return
            proc = subprocess.run(
                [sys.executable, '-I', '-S', '-B', '-c', CHECK_ENTRY],
                stdin=entry,
                cwd='/tmp',
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=12,
            )
    except (FileNotFoundError, IsADirectoryError):
        raise Reject('script_missing') from None
    except subprocess.SubprocessError:
        raise Reject('script_check_failed') from None
    result = proc.stdout.strip()
    if result == b'empty':
        raise Reject('script_empty')
    if match := re.fullmatch(rb'syntax ([0-9]{1,10})', result):
        if line := int(match[1]):
            print(f'入口脚本第 {line} 行有语法错误', flush=True)
        raise Reject('script_syntax')
    if not re.fullmatch(rb'[0-9a-f]{64}', result):
        raise Reject('script_check_failed')
    return result.decode('ascii')
