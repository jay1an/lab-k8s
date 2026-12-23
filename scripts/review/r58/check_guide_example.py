"""Run inside the disposable T4 Job. The only argument is the bundled tutorial."""
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile


def main(source):
    assert os.getuid() != 0 and not Path('/var/run/secrets/kubernetes.io/serviceaccount/token').exists()
    with tempfile.TemporaryDirectory(dir='/tmp') as directory:
        project = Path(directory)
        (project / 'train.py').write_text(source, encoding='utf-8')
        args = [sys.executable, '-IB', 'train.py', '--epochs', '20']
        log = subprocess.check_output(args, cwd=project, text=True, timeout=40)
        losses = [float(x) for x in re.findall(r'loss=(\d+\.\d+)', log)]
        assert 'T4' in log and 'epoch 20/20' in log and len(losses) == 5
        assert losses[-1] < losses[0] * 0.001
        print(log, end='')

        # Read the actual output back in a fresh interpreter context, on CPU.
        import torch
        saved, = (project / 'outputs').glob('linear-*.pt')
        assert str(saved.relative_to(project)) in log
        weights = torch.load(saved, weights_only=True, map_location='cpu')
        model = torch.nn.Linear(1, 1)
        model.load_state_dict(weights)
        assert abs(model.weight.item() - 3) < 0.1
        assert abs(model.bias.item() - 2) < 0.1
        print('Student example checkpoint verified')


if __name__ == '__main__':
    main(sys.argv[1])
