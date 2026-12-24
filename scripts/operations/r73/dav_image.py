"""Local build pins. The candidate is separate from the active runtime setting."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CANDIDATE = 'lab.local/lab-exchange-dav@sha256:b3097a1d15555c575da9ef400e6130c40e26b04b2442d39b2767735131c60527'
PROGRAMS = {
    'current': 'b7139a67c22763b661cadb9d1f3bbadd70afc6d52cf715f01a03f64bb1193ae2',
    'candidate': 'b02a01b6fb66f72df4b3432c1272195a63a886369db775bd586adf1cca141d7d',
}


def find_layout():
    digest = CANDIDATE.split('@')[1]
    for receipt in sorted((ROOT / 'target').glob('r50-dav.*/digest')):
        if receipt.read_text().strip() != digest:
            continue
        program = receipt.parent / 'context/bin/exchange-dav'
        layout = receipt.parent / 'oci'
        if hashlib.sha256(program.read_bytes()).hexdigest() != PROGRAMS['candidate']:
            raise SystemExit('tested program differs from the build output')
        manifest, = json.loads((layout / 'index.json').read_text())['manifests']
        if manifest['digest'] != digest:
            raise SystemExit('incorrect OCI manifest')
        return layout
    raise SystemExit('verified R73 build missing, see scripts/review/r50/build-dav.sh')


if __name__ == '__main__':
    print(CANDIDATE.split('sha256:')[1], find_layout().relative_to(ROOT))
