"""Named test phases. No target overrides. All phases check the exact pilot identity."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trial_account import activate, check, exclusive, provision, row, show, sync
from worker import trace


def main(action):
    if action == 'retained':
        import trial_graduation

        trial_graduation.readback()
        return
    with exclusive() as (session, data):
        if action == 'create':
            provision(session, data)
            return
        check(data.get('request_id'))
        current = row(session, data)
        if action == 'status':
            show(current)
            return
        if action == 'activate':
            activate(session, data)
            return
        check(data.get('identity') and data['coder_user_id'] == current['coder_user_id'])
        if action == 'sync':
            sync(session, data)
            return
        if action in ('on', 'partial', 'off', 'reopen'):
            import trial_storage

            trial_storage.exercise(session, data, action)
            return
        if action == 'train':
            import trial_training

            trial_training.exercise(session, data)
            return
        if action in ('workspace', 'code', 'gpu', 'revoked'):
            import trial_workspace

            trial_workspace.exercise(session, data, action)
            return
        if action == 'graduate':
            import trial_graduation

            trial_graduation.exercise(session, data)
            return
        raise ValueError('unknown trial step')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        'action',
        choices=[
            'create',
            'activate',
            'status',
            'sync',
            'on',
            'partial',
            'off',
            'reopen',
            'train',
            'workspace',
            'code',
            'gpu',
            'revoked',
            'graduate',
            'retained',
        ],
    )
    try:
        main(parser.parse_args().action)
    except (Exception, SystemExit) as error:
        if isinstance(error, SystemExit) and not error.code:
            raise
        trace(error)
        sys.exit(1)
