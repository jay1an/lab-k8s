"""Fixed Job entrypoint. runner.go embeds the ZIP in the isolated -c argument.

Import the entire trusted package before opening any project files. Only the
temporary archive is added to the import path, never Home or the work tree.
"""

import base64
import errno
import json
import os
import signal
import sys
import tempfile
import time


def load_runner():
    with tempfile.NamedTemporaryFile(dir='/tmp', suffix='.zip') as bundle:
        bundle.write(base64.b64decode(b'@LAB_RUNNER_ZIP@', validate=True))
        bundle.flush()
        sys.path.insert(0, bundle.name)
        try:
            from lab_runner.launch import train
            from lab_runner.paths import Reject
            from lab_runner.preparation import prepare

            return Reject, prepare, train
        finally:
            sys.path.pop(0)


Reject, prepare, train = load_runner()


def main():
    os.umask(0o077)
    args = json.loads(base64.b64decode(sys.argv[1], validate=True))
    phase, spec = args['phase'], args['spec']
    remaining = int(args['deadline'] - time.time())
    if remaining <= 0:
        return 124
    signal.signal(signal.SIGALRM, lambda *_: os._exit(124))
    signal.alarm(remaining)
    try:
        if phase == 'prepare':
            contract = prepare(spec, args['id'], example=args.get('example'), expected=args.get('contract'))
            with open('/dev/termination-log', 'w') as out:
                out.write(contract)
            print('已准备项目副本', flush=True)
            return 0
        if phase == 'train':
            return train(
                spec,
                args['contract'],
                hardware=args.get('hardware'),
                group=args.get('group'),
                checkpoint=args.get('checkpoint'),
            )
        raise Reject('bad_phase')
    except Reject as e:
        reason = str(e)
    except OSError as e:
        reason = {
            errno.ENOENT: 'directory_missing',
            errno.ELOOP: 'unsafe_file',
            errno.ENOTDIR: 'unsafe_file',
            errno.ENOSPC: 'storage_full',
            errno.EDQUOT: 'storage_full',
            errno.EEXIST: 'output_exists',
        }.get(e.errno, 'storage_error')
    except (ValueError, UnicodeError):
        reason = 'bad_path'
    # Only trusted preparation exit diagnostics are consumed by the controller.
    with open('/dev/termination-log', 'w') as out:
        out.write(reason)
    print('任务启动失败' if phase == 'train' else '准备任务失败', reason, flush=True)
    return 65


if __name__ == '__main__':
    raise SystemExit(main())
