"""Run a synthetic GPU from a student approval through Runtime Job construction."""

import json
from pathlib import Path
import tempfile

from ..isolated import ROOT, postgres


def check(review):
    # Go overlays are visible only to these test commands. No build or
    # release tool sees this model, image digest or additional test files.
    source = ROOT / 'services'
    data = source / 'training-hardware/catalog.json'
    examples = Path(__file__).parent
    with tempfile.TemporaryDirectory(dir=review.env['TMPDIR']) as tmp:
        folder = Path(tmp)
        alternate = folder / 'catalog.json'
        catalog = json.loads(data.read_text())
        catalog.append(
            dict(
                catalog[0],
                gpu_type_id='fixture-80gb',
                gpu_tier='standard',
                product='Fixture 80',
                node_model='Fixture-80',
                compute_capability='9.0',
                nominal_memory_gib=80,
                visible_memory_mib=81000,
                max_cards=8,
                environment='fixture-pytorch',
                image_digest='sha256:' + 'e' * 64,
            )
        )
        alternate.write_text(json.dumps(catalog))
        overlay = folder / 'overlay.json'
        paths = {'policy': 'store', 'runtime': 'training'}
        replacements = {str(data): str(alternate)}
        # The synthetic environment has two eight-card machines. Only
        # four cards per host have been certified for this cross-host test.
        hosts = ['lab-eight-01', 'lab-eight-02']
        profile = catalog[-1]
        additions = {
            'fleet.json': [
                dict(name=host, gpu_type_id=profile['gpu_type_id'], cards=8, storage=False)
                for host in hosts
            ],
            'pairs.json': [
                dict(gpu_type_id=profile['gpu_type_id'], environment=profile['environment'],
                     image_digest=profile['image_digest'], driver='580.178.04', cards_per_node=4,
                     nodes=hosts)
            ],
        }
        for name, rows in additions.items():
            original = data.parent / name
            copy = folder / name
            copy.write_text(json.dumps(json.loads(original.read_text()) + rows))
            replacements[str(original)] = str(copy)
        for service, package in paths.items():
            test = source / f'lab-{service}' / 'internal' / package / 'expansion_test.go'
            if test.exists():
                raise ValueError(f'test path already used: {test}')
            replacements[str(test)] = str(examples / f'{service}_test.go')
        overlay.write_text(json.dumps({'Replace': replacements}))

        env = dict(review.env, LAB_FIXTURE_PLANS=tmp)
        args = ['go', 'test', '-v', '-count=1', '-overlay', overlay, '-run', '^TestTrainingExpansion$']
        if review.options.race:
            args.append('-race')
        with postgres() as pg:
            review.run(
                'expansion-policy',
                [*args, './internal/store'],
                cwd=source / 'lab-policy',
                env={**pg, **env, 'PATH': pg['PATH']},
            )
        if not all((folder / f'{name}.json').is_file() for name in ('prepare', 'train', 'pair', 'peer')):
            raise RuntimeError('missing synthetic Policy plans')
        review.run('expansion-runtime', [*args, './internal/training'], cwd=source / 'lab-runtime', env=env)
        for service in paths:
            result = (review.logs / f'expansion-{service}.log').read_text()
            if '--- PASS: TestTrainingExpansion ' not in result:
                raise RuntimeError(f'missing {service} training expansion evidence')
