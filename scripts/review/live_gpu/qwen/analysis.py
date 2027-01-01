"""Verify the actual measurements and artifacts without loading PyTorch."""

import hashlib
import json
import math
import statistics
from datetime import datetime, timedelta

from .prepare import MODEL, MODEL_FILES, digest


def expect(ok, why):
    if not ok:
        raise ValueError(why)


def verify_queue(sample, grant):
    """A CPU preparation delay must not extend the 24-hour window or start the GPU clock."""

    def stamp(name):
        value = sample.get(name)
        expect(isinstance(value, str), 'missing queue timestamp ' + name)
        parsed = datetime.fromisoformat(value)
        expect(parsed.tzinfo is not None, 'queue timestamp without timezone')
        return parsed

    created, queued = stamp('created_at'), stamp('queued_at')
    limit, approval = stamp('queue_expires_at'), stamp('approval_expires_at')
    expect(limit == created + timedelta(hours=24), 'queue deadline not measured from submission')
    expect(approval == datetime.fromisoformat(grant['valid_until']), 'approval expiry mismatch')
    dispatched = datetime.fromisoformat(grant['dispatched_at'])
    expect(created <= queued <= dispatched < min(limit, approval), 'dispatch outside queue window')
    expect(not sample.get('deadline') and not sample.get('placement'), 'queued job already assigned')


def inspect_adapter(path):
    """Bound the safetensors header and validate the exact Q/V projection layout."""
    with path.open('rb') as stream:
        size = int.from_bytes(stream.read(8), 'little')
        expect(0 < size < 65536, 'invalid adapter header')
        header = json.loads(stream.read(size))
        data = stream.read(8 << 20)
        expect(stream.read(1) == b'', 'unexpected extra content')
    header.pop('__metadata__', None)
    expected = {}
    for layer in range(24):
        for target, dim in [('q_proj', 896), ('v_proj', 128)]:
            key = f'base_model.model.model.layers.{layer}.self_attn.{target}.lora_'
            expected[key + 'A.weight'] = [8, 896]
            expected[key + 'B.weight'] = [dim, 8]
    expect(header.keys() == expected.keys(), 'incomplete LoRA layers')
    ranges = []
    h = hashlib.sha256()
    for name, item in sorted(header.items()):
        start, stop = item['data_offsets']
        shape = item['shape']
        expect(
            item['dtype'] == 'F32'
            and 0 <= start < stop <= len(data)
            and stop - start == 4 * math.prod(shape),
            'invalid adapter tensor',
        )
        expect(shape == expected[name], 'unexpected LoRA shape')
        ranges.append((start, stop))
        h.update(f'{name} torch.float32 {shape}\n'.encode())
        h.update(data[start:stop])
    cursor = 0
    for start, stop in sorted(ranges):
        expect(cursor == start, 'overlapping or missing tensor')
        cursor = stop
    expect(cursor == len(data) == 540672 * 4, 'incomplete LoRA')
    return h.hexdigest()


def read(run):
    expect(run.data.get('verified'), 'browser or readback not verified')
    expected_files = (
        {'report.json', 'checkpoint.safetensors'}
        if run.mode == 'interrupt'
        else {'report.json', 'adapter_model.safetensors', 'adapter_config.json'}
    )
    expect(set(run.data['outputs']) == expected_files, 'wrong output files')
    for name, expected in run.data['outputs'].items():
        expect(digest(run.folder / name) == expected, 'local result changed')
    report = json.loads((run.folder / 'report.json').read_text())
    contract = report['contract']
    if run.cards == 4:
        expect(run.data.get('hosts') == ['lab-t4-01', 'lab-t4-02'], 'wrong host pair')
    else:
        expect(run.data.get('pod_node') in ('lab-t4-01', 'lab-t4-02'), 'unknown host')
    expect(
        report['base'] == 494032768
        and report['trainable'] == 540672
        and report['mode'] == run.mode
        and contract['world'] == run.cards
        and contract['steps'] == run.steps
        and contract['batch'] == run.batch
        and contract['micro'] == run.micro
        and contract['files'] == run.suite.data['files']
        and all(contract['files'][k] == v for k, v in MODEL_FILES.items()),
        'model, sample or shape changed',
    )
    expect(
        contract['source'] == {k[4:]: v for k, v in run.data['project'].items() if k.startswith('src/')},
        'training code changed between project and execution',
    )
    if run.mode == 'interrupt':
        expect(
            run.data['cancelled']
            and report['checkpoint']
            == run.data['checkpoint']
            == run.data['outputs']['checkpoint.safetensors'],
            'no durable checkpoint',
        )
    else:
        config = json.loads((run.folder / 'adapter_config.json').read_text())
        expect(
            config['base_model_name_or_path'] == MODEL
            and config['r'] == 8
            and set(config['target_modules']) == {'q_proj', 'v_proj'}
            and config['lora_alpha'] == 16,
            'wrong adapter configuration',
        )
        expect(
            report['export'] == run.data['outputs']['adapter_model.safetensors']
            and inspect_adapter(run.folder / 'adapter_model.safetensors') == report['weights'],
            'different adapter tensors',
        )
        expect(report['after']['count'] == 512 and math.isfinite(report['after']['loss']), 'bad validation')
    return report


def throughput(report):
    """Sum counts and durations, never take an unweighted mean of rates."""
    world = report['contract']['world']
    batch = report['contract']['batch']
    samples, tokens, seconds, steps = 0, 0, 0, []
    devices, ranks, network = {}, {}, []
    for part in report['segments']:
        stats = part['stats']
        times = part['ranks']
        expect(
            len(times) == world
            and stats['steps'] > 0
            and stats['examples'] == stats['steps'] * batch
            and 0 < stats['prompt_tokens'] <= stats['examples'] * 96
            and all(
                len(t['step_seconds']) == stats['steps']
                and 0 < t['seconds'] < math.inf
                and all(0 < step < math.inf for step in t['step_seconds'])
                for t in times
            ),
            'bad coverage',
        )
        expect(
            len(part['losses']) == part['stop'] - part['start']
            and all(math.isfinite(loss) for loss in part['losses']),
            'invalid losses',
        )
        duration = max(t['seconds'] for t in times)
        expect(duration == stats['seconds'] and duration > 0, 'bad time base')
        seconds += duration
        samples += stats['examples']
        tokens += stats['prompt_tokens']
        steps.extend(max(group) for group in zip(*(row['step_seconds'] for row in times), strict=True))
        # Two local processes see the same Pod interface. Count only one
        # process on each host. Do not sum incoming and outgoing on a link.
        network.append([r['tx'] for r in times[::2]])
        for i, row in enumerate(times):
            ranks[i] = max(ranks.get(i, 0), row['allocated'])
            expect(
                len(row['gpu']) == (min(2, world) if i % 2 == 0 else 0), 'GPU sampling must be once per host'
            )
            for index, value in row['gpu'].items():
                entries = devices.setdefault((i, index), [])
                entries.append(value)
    expect(
        len(devices) == world
        and all(
            v['samples'] > 0 and 0 <= v['util_pct'] <= 100 and v['peak_mib'] > 0
            for group in devices.values()
            for v in group
        ),
        'missing device measurements',
    )
    gpu_util = [
        sum(v['util_pct'] * v['samples'] for v in group) / sum(v['samples'] for v in group)
        for group in devices.values()
    ]
    return dict(
        examples=samples,
        active_s=seconds,
        prompt_tokens=tokens,
        rate=samples / seconds,
        tokens_s=tokens / seconds,
        padded_s=samples * 96 / seconds,
        mid_ms=statistics.median(steps) * 1000,
        p95_ms=sorted(steps)[math.ceil(len(steps) * 0.95) - 1] * 1000,
        mean_util=statistics.mean(gpu_util),
        gpu_mib=[max(d['peak_mib'] for d in group) for group in devices.values()],
        allocated_mib=[v / 2**20 for v in ranks.values()],
        host_tx_gbps=[sum(host) * 8 / seconds / 1e9 for host in zip(*network, strict=True)],
    )


def resume_match(full, stopped, resumed):
    expect(
        full['contract'] == stopped['contract'] == resumed['contract']
        and full['initial'] == stopped['initial'] == resumed['initial'],
        'different benchmark contracts',
    )
    expect(
        len(full['segments']) == 2 and len(stopped['segments']) == len(resumed['segments']) == 1,
        'incorrect segment counts',
    )
    a, b = full['segments']
    first, last = stopped['segments'][0], resumed['segments'][0]
    step = full['contract']['steps'] // 2
    expect(
        first['start'] == 0
        and first['stop'] == step == last['start']
        and last['stop'] == 2 * step
        and resumed['consumed'] == step * full['contract']['batch'],
        'skipped or replayed samples',
    )
    expect(resumed['resumed'] == first['identity'], 'restored state mismatch')
    losses = a['losses'] + b['losses']
    other = first['losses'] + last['losses']
    expect(len(losses) == len(other) == 2 * step, 'missing optimizer steps')
    return dict(
        resume_step=step,
        skipped_examples=resumed['consumed'],
        restore_exact=True,
        midpoint_equal=a['identity'] == first['identity'],
        final_state_equal=b['identity'] == last['identity'],
        weights_equal=full['weights'] == resumed['weights'],
        max_abs_loss_delta=max(abs(x - y) for x, y in zip(losses, other, strict=True)),
        validation_equal=full['after'] == resumed['after'],
    )


def communication(report):
    """Report payload/time for all-reduce, not an inferred hardware link rate."""
    n = report['trainable'] * 4
    runs = report['all_reduce']
    expect(
        [r['bytes'] for r in runs] == [n, 64 << 20]
        and all(
            len(r['seconds']) == 9
            and all(0 < x < math.inf for x in r['seconds'])
            and r['median'] == statistics.median(r['seconds']) > 0
            for r in runs
        ),
        'missing collective samples',
    )
    gradient, large = runs
    local = report['probe']['local']
    synced = report['probe']['synced']
    for probe in (local, synced):
        expect(
            len(probe['seconds']) == 8
            and all(0 < t < math.inf for t in probe['seconds'])
            and probe['median'] == statistics.median(probe['seconds']) > 0,
            'invalid comparison',
        )
    return dict(
        gradient_bytes=n,
        gradient_ms=1000 * gradient['median'],
        large_ms=large['median'] * 1000,
        large_payload_mib_s=64 / large['median'],
        local_ms=local['median'] * 1000,
        synced_ms=synced['median'] * 1000,
        difference=(synced['median'] - local['median']) / synced['median'],
        diagnostic_seconds=report['diagnostic_seconds'],
    )
