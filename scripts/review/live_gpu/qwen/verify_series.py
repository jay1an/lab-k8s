"""Recompute the QA comparison locally. No cluster queries or training."""

import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from live_gpu.qwen.analysis import communication, expect, read, resume_match, throughput
from live_gpu.qwen.campaign import CASES, ROOT, Campaign, Experiment
from live_gpu.qwen.prepare import MODEL, REVISION, CORPUS, SPLIT_REVISION, verified
from live_gpu.qwen.training.schedule import ordered


def coverage(report, rows):
    """Independently recover the prompt counts for the two timed intervals."""
    spec = report['contract']
    steps, batch = spec['steps'], spec['batch']
    half = steps // 2
    samples = ordered(rows, batch, steps, spec['seed'])
    ranges = {'complete': [(0, half), (half, steps)], 'interrupt': [(0, half)], 'resume': [(half, steps)]}
    expect([(s['start'], s['stop']) for s in report['segments']] == ranges[report['mode']], 'step boundaries')
    for part in report['segments']:
        stats = part['stats']
        first, last = part['start'] + 8, part['stop']
        timed = samples[first * batch : last * batch]
        expect(
            stats['steps'] == last - first
            and stats['examples'] == len(timed)
            and stats['prompt_tokens'] == sum(len(row[1]) for row in timed),
            'incorrect measured samples',
        )
        expect(part['adapter'] != report['initial'], 'unchanged adapter')
    return len(samples), sum(row[2] for row in samples)


def results(run, report, data):
    total, positive = coverage(report, data['train'])
    measured = throughput(report)
    expect(
        len(measured['gpu_mib']) == run.cards and 0 < run.data['card_seconds'] <= run.cards * 300,
        'missing GPU or simulated receipt',
    )
    expect(measured['active_s'] < run.data['seconds'], 'incorrect total time')
    info = dict(
        cards=run.cards,
        nodes=len(run.data['hosts']) if run.cards == 4 else 1,
        batch=run.batch,
        micro=run.micro,
        accumulation=run.batch // (run.micro * run.cards),
        planned_steps=run.steps,
        planned_examples=total,
        planned_positive_examples=positive,
        job_s=run.data['seconds'],
        simulated_card_seconds=run.data['card_seconds'],
        measured=measured,
        report_sha256=run.data['outputs']['report.json'],
    )
    if run.mode != 'interrupt':
        info.update(validation=report['after'], adapter_tensor_sha256=report['weights'])
    if run.mode == 'complete' and run.cards > 1:
        info['collective'] = communication(report)
    return info


def scaling(cases, group):
    one, two, four = [cases[key] for key in group]
    expect([r['cards'] for r in (one, two, four)] == [1, 2, 4], 'incorrect placements')
    expect(
        len(
            {
                (r['batch'], r['planned_steps'], r['measured']['examples'], r['measured']['prompt_tokens'])
                for r in (one, two, four)
            }
        )
        == 1,
        'unequal work',
    )
    output = {}
    for name, r in zip(group[:2], [one, two]):
        factor = four['measured']['rate'] / r['measured']['rate']
        output[name] = dict(
            throughput_ratio=factor,
            parallel_efficiency=factor * r['cards'] / 4,
            job_seconds_saved=r['job_s'] - four['job_s'],
            card_seconds_ratio=four['simulated_card_seconds'] / r['simulated_card_seconds'],
        )
    return output


def compare(suite, attempts):
    native = suite.data.get('native')
    selected = ('four', 'interrupt', 'resume') if native else tuple(CASES)
    expect(set(attempts) <= set(selected), 'unused attempt')
    jobs = {name: Experiment(suite, name, attempts.get(name, 1)) for name in selected}
    expect(len(set(job.data['task'] for job in jobs.values())) == len(jobs), 'not independent submissions')
    path = verified(ROOT / 'prepared/pairs.json', suite.data['files']['pairs.json'])
    data = json.loads(path.read_text())
    expect(
        data['model'] == MODEL
        and data['revision'] == REVISION
        and data['corpus'] == CORPUS
        and data['corpus_revision'] == SPLIT_REVISION
        and len(data['validation']) == 512,
        'inputs differ',
    )
    reports = {key: read(job) for key, job in jobs.items()}
    ref = reports['four']
    for report in reports.values():
        expect(
            all(
                report[k] == ref[k] for k in ('base', 'initial', 'torch', 'transformers', 'peft', 'trainable')
            )
            and report['contract']['seed'] == 283,
            'different weights or software',
        )
        if report['mode'] != 'resume':
            expect(report['before'] == ref['before'], 'initial validation mismatch')
        if report['mode'] == 'complete':
            expect(
                math.isfinite(report['after']['loss']) and report['after']['loss'] < ref['before']['loss'],
                'no validation loss reduction',
            )
    if not native:
        expect(
            all(
                reports[c]['contract']['source'] == reports['bulkfour']['contract']['source']
                for c in ('bulkone', 'bulktwo')
            ),
            'inconsistent large-batch code',
        )
    recovery = resume_match(ref, reports['interrupt'], reports['resume'])
    expect(
        all(
            recovery[k]
            for k in (
                'restore_exact',
                'midpoint_equal',
                'final_state_equal',
                'weights_equal',
                'validation_equal',
            )
        )
        and recovery['max_abs_loss_delta'] == 0,
        'deterministic recovery not reproduced',
    )
    checkpoint = jobs['interrupt'].folder / 'checkpoint.safetensors'
    if native:
        parent = jobs['interrupt']
        child = jobs['resume']
        expect(
            not suite.data.get('resume')
            and native['digest'] == reports['interrupt']['checkpoint'] == reports['resume']['checkpoint_sha']
            and native['bytes'] == checkpoint.stat().st_size
            and native['parent'] == parent.data['task'] == reports['resume']['parent']
            and native['project'] == parent.data['project'] == child.data['project']
            and child.data['grant'] != parent.data['grant']
            and child.data.get('missing_verified') is True,
            'historical task, no-card rejection, new grant or source checkpoint mismatch',
        )
        recovery['native'] = True
    else:
        expect(suite.data['resume'] == reports['interrupt']['checkpoint'], 'wrong input checkpoint')
    recovery['checkpoint_bytes'] = checkpoint.stat().st_size
    cases = {name: results(job, reports[name], data) for name, job in jobs.items()}
    groups = {} if native else {
        'fixed_micro_8': ('one', 'two', 'four'),
        'single_pass_32': ('onebatch', 'twobatch', 'four'),
        'fixed_micro_32': ('bulkone', 'bulktwo', 'bulkfour'),
    }
    return dict(
        model=MODEL,
        model_revision=REVISION,
        dataset=CORPUS,
        dataset_revision=SPLIT_REVISION,
        base_parameters=ref['base'],
        trainable_parameters=ref['trainable'],
        environment={k: ref[k] for k in ('torch', 'transformers', 'peft')},
        validation_before=ref['before'],
        cases=cases,
        resume=recovery,
        four_vs_baselines={key: scaling(cases, group) for key, group in groups.items()},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sequence', type=int, choices=range(1, 10), default=1)
    parser.add_argument('--attempt', action='append', default=[], metavar='CASE=N')
    args = parser.parse_args()
    attempts = {}
    for pair in args.attempt:
        case, _, attempt = pair.partition('=')
        if case not in CASES or case in attempts or len(attempt) != 1 or attempt not in '123456789':
            parser.error('each --attempt must be a distinct CASE=N between 1 and 9')
        attempts[case] = int(attempt)
    print(json.dumps(compare(Campaign(args.sequence), attempts), indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
