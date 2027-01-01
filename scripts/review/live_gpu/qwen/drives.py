"""Stage one shared read-only Qwen copy and distinct projects for each run."""

import hashlib
import json
from pathlib import Path
from urllib.parse import quote

from live_gpu.stopped_disks import EXCHANGE, readings
from live_gpu.qwen.prepare import HERE, MODEL_FILES, digest, verified
from qa_dav import PROJECTS, RESULTS, require


def put_checked(files, path, source, expected):
    """Never replace a file, and stream back the contents before accepting them."""
    verified(source, expected)
    url = files.base + quote(path, safe='/')
    if not files.exists(path):
        with source.open('rb') as data:
            with files.session.put(
                url, data=data, headers={'If-None-Match': '*'}, allow_redirects=False, timeout=(10, 240)
            ) as saved:
                require(saved.status_code == 201, 'cannot create ' + path + ' HTTP ' + str(saved.status_code))
    with files.session.get(url, stream=True, allow_redirects=False, timeout=(10, 180)) as readback:
        require(readback.status_code == 200, 'no readback for ' + path)
        hasher = hashlib.sha256()
        for block in readback.iter_content(1 << 20):
            hasher.update(block)
        require(hasher.hexdigest() == expected, 'readback mismatch for ' + path)
        print('PASS Cloud readback', source.name, source.stat().st_size, 'bytes')


def inputs(root):
    files = json.loads((root / 'prepared/input.json').read_text())
    require(
        set(files) == set(MODEL_FILES) | {'offline.zip', 'pairs.json'}
        and all(files[name] == value for name, value in MODEL_FILES.items()),
        'wrong inputs',
    )
    return files


def stage(suite, files, session, root):
    home, exchange = readings(session)
    require(
        home['available_bytes'] > 512 << 20 and exchange['available_bytes'] > 1500 << 20,
        'insufficient QA storage',
    )
    manifest = inputs(root)
    dest = EXCHANGE + '/' + suite.name
    if not suite.data.get('files'):
        require(not files.exists(dest), 'input name is occupied')
        suite.save(files=manifest)
    require(suite.data['files'] == manifest, 'inputs changed')
    if not files.exists(dest):
        files.call('MKCOL', dest, [201])
    require(files.names(dest) <= set(manifest), 'unexpected file in QA drive')
    for name, value in sorted(manifest.items()):
        source = root / ('assets' if name in MODEL_FILES else 'prepared') / name
        put_checked(files, dest + '/' + name, source, value)
    require(files.names(dest) == set(manifest), 'incomplete input')
    suite.save(ready=True)


def project(run, suite, files, resume):
    base = PROJECTS + '/' + run.name
    plan = dict(
        mode=run.mode,
        steps=run.steps,
        files=suite.data['files'],
        cards=run.cards,
        batch=run.batch,
        micro=run.micro,
    )
    if resume:
        plan['checkpoint'] = resume
    sources = {'src/' + p.name: p.read_bytes() for p in sorted((HERE / 'training').glob('*.py'))}
    sources['plan.json'] = json.dumps(plan, sort_keys=True, indent=2).encode()
    sources['wheels.json'] = (HERE / 'wheels.json').read_bytes()
    if not run.data.get('project'):
        require(not files.exists(base), 'project name is occupied')
    run.save(project={k: hashlib.sha256(v).hexdigest() for k, v in sources.items()})
    for folder in (base, base + '/src'):
        if not files.exists(folder):
            files.call('MKCOL', folder, [201])
    for name, data in sources.items():
        path = base + '/' + name
        if not files.exists(path):
            files.call('PUT', path, [201], data=data, headers={'If-None-Match': '*'})
        files.confirm(path, data)
    require(
        files.names(base) == {'plan.json', 'wheels.json', 'src'}
        and files.names(base + '/src') == {Path(name).name for name in sources if name.startswith('src/')},
        'unexpected QA project files',
    )


def download(run, files, folder):
    """Only allow the specific QA artifacts, never load user Python or pickle."""
    dest = RESULTS + '/' + run.data['task'] + '/outputs'
    names = {'report.json': 1 << 20}
    if run.mode == 'interrupt':
        names['checkpoint.safetensors'] = 32 << 20
    else:
        names.update({'adapter_config.json': 64 << 10, 'adapter_model.safetensors': 8 << 20})
    require(files.names(dest) == names.keys(), 'unexpected output filenames')
    folder.mkdir(mode=0o700, exist_ok=True)
    manifest = {}
    for name, limit in names.items():
        path = folder / name
        with files.call('GET', dest + '/' + name, [200], stream=True) as stream:
            with path.with_suffix('.new').open('wb') as output:
                for block in stream.iter_content(1 << 20):
                    require(output.tell() + len(block) <= limit, 'artifact too large')
                    output.write(block)
            path.with_suffix('.new').replace(path)
        manifest[name] = digest(path)
    run.save(outputs=manifest)
    return json.loads((folder / 'report.json').read_text())
