"""Small additions to the existing approved single-account browser trial."""
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[3] / 'services/lab-runtime/internal/training/examples/train_ddp.py'


def project(data_directory):
    """Run the exact student example. Only the test harness adds I/O assertions."""
    before = f"""
from pathlib import Path
import json, os, sys
import boltons

data = Path({data_directory!r})
assert data.samefile('/input') and os.statvfs(data).f_flag & os.ST_RDONLY
assert (data/'proof.txt').read_text() == sys.argv[2]
assert os.environ['WORLD_SIZE'] == '2' and os.environ['LOCAL_WORLD_SIZE'] == '2'
mode, proof = sys.argv[1:]
sys.argv = sys.argv[:1]
print('R69_RELATIVE_PASS', flush=True)
"""
    after = """
assert torch.cuda.device_count() == 2 and torch.version.cuda == '12.8'
if int(os.environ['RANK']) == 0:
    checkpoint = Path("outputs/last.ckpt")
    assert torch.load(checkpoint, weights_only=True, map_location="cpu")["epoch"] == 20
    checkpoint.unlink()
    out, = Path('outputs').iterdir()
    assert out.is_file() and out.name.startswith('ddp-') and out.suffix == '.pt'
    # Match the existing QA archive shape, without leaving a second copy.
    out.rename('result.pt')
    Path('outputs').rmdir()
    trained = nn.Linear(1, 1)
    trained.load_state_dict(torch.load('result.pt', weights_only=True, map_location='cpu'))
    x = torch.linspace(-1, 1, 1024).reshape(-1, 1)
    y = 3*x + 2
    with torch.no_grad():
        initial = float(y.square().mean())
        final = float((trained(x) - y).square().mean())
    assert final < initial * .001
    Path('result.json').write_text(json.dumps(dict(proof=proof, mode=mode, initial=initial, final=final)))
    print('R58_FINISHED ok', flush=True)
"""
    return before + EXAMPLE.read_text() + after


def check_job(job, check):
    s, p = job['spec'], job.get('placement', {})
    check(s.get('gpu_count') == 2 and s.get('gpu_type_id') == 'tesla-t4-16gb' and
          s.get('launcher') == 'torchrun' and s.get('gpu_tier') == 'standard' and
          s.get('environment') == 'pytorch-2.7.1-cu128', 'wrong double-card request')
    if job['status'] != 'succeeded':
        return
    check(p.get('node') in ('lab-t4-01', 'lab-t4-02') and p.get('confirmed') and
          p.get('pytorch') == '2.7.1+cu128' and p.get('cuda') == '12.8' and
          p.get('compute_capability') == '7.5' and p.get('driver_cuda'), 'hardware record missing')
    log = job['log_tail']
    check(all(v in log for v in ('2 × Tesla T4', 'CUDA 12.8', p['driver'], 'GPU 0', 'GPU 1',
                                 'epoch 20/20', 'R58_FINISHED ok')), 'missing distributed output')
    print('PASS confirmed', p['node'], p['driver'], 'two ranks, DDP, CPU reload and convergence')
