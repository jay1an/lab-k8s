"""Run from the portal with python src/fit.py --data /input.

A fresh task can resume from a verified mid-run checkpoint on the selected
read-only drive. There is no on-node persistent state or network download.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import time

import torch
import torch.distributed as dist

from checkpoint import parameters, persist, restore, snapshot, tensors_hash
from learning import Batches, SEED, make_model
from measure import Window, clock, collect, collective, summarize
from runtime import barrier, check, runtime, sha

OUTPUT = Path('outputs')
WARMUP = 8


def probe(batches, network, opt, scaler, local):
    """A/B final-backward synchronization with fixed weights, without stepping."""
    durations = {False: [], True: []}
    with torch.random.fork_rng(devices=[local]):
        for i in range(9):
            for sync in ((False, True) if i % 2 == 0 else (True, False)):
                opt.zero_grad(set_to_none=True)
                barrier()
                t = clock()
                batches.gradients(network, scaler, i, sync=sync)
                elapsed = clock() - t
                if i > 0:
                    durations[sync].append(elapsed)
    opt.zero_grad(set_to_none=True)
    result = {}
    for flag, key in ((False, 'local'), (True, 'synced')):
        times = [max(batch) for batch in zip(*collect(durations[flag]))]
        result[key] = dict(seconds=times, median=statistics.median(times))
    return result


def segment(batches, network, opt, scheduler, scaler, start, stop, local):
    losses, times = [], []
    window = Window(local)
    try:
        for step in range(start, stop):
            measured = step >= start + WARMUP
            if step == start + WARMUP:
                window.start()
            t = clock()
            opt.zero_grad(set_to_none=True)
            losses.append(batches.gradients(network, scaler, step))
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(network.parameters(), 1., error_if_nonfinite=True)
            scaler.step(opt)
            scaler.update()
            scheduler.step()
            if measured:
                times.append(clock() - t)
        local_data = window.finish()
    finally:
        window.stop()
    values = torch.stack(losses)
    if dist.is_initialized():
        dist.all_reduce(values)
        values /= dist.get_world_size()
    check(torch.isfinite(values).all(), 'non-finite training loss')
    ranks = collect(dict(local_data, step_seconds=times))
    first = (start + WARMUP) * batches.batch
    last = stop * batches.batch
    summary = summarize(ranks, sum(batches.lengths[first:last]), batches.width, last-first)
    return dict(start=start, stop=stop, losses=values.tolist(), ranks=ranks, stats=summary)


def save_report(report, rank):
    if rank == 0:
        tmp = OUTPUT / 'report.part'
        with tmp.open('x') as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, OUTPUT / 'report.json')
    barrier()


def execute(source, plan, rank, world, local, resume=None):
    import peft
    import transformers

    if resume:
        # Native continuation reuses the interrupted project's original plan.
        # Every rank must see the same immutable mount, never a staged input.
        check(plan['mode'] == 'interrupt' and resume == Path('/resume/checkpoint.safetensors')
              and str(resume) == os.environ.get('LAB_RESUME_CHECKPOINT')
              and os.statvfs(resume).f_flag & os.ST_RDONLY and not (source / 'resume.safetensors').exists(),
              'expected a read-only historical checkpoint')
        plan = dict(plan, mode='resume', checkpoint=os.environ['LAB_RESUME_SHA256'])
    else:
        check('LAB_RESUME_CHECKPOINT' not in os.environ, 'missing --resume')
    steps = plan['steps']
    half = steps // 2
    check(steps in (64, 96) and plan['mode'] in ('complete', 'interrupt', 'resume'), 'invalid plan')
    contract = dict(steps=steps, world=world, batch=plan['batch'], micro=plan['micro'], seed=SEED,
                    files=plan['files'], source={p.name: sha(p) for p in Path('src').glob('*.py')})
    report = dict(contract=contract, torch=str(torch.__version__), transformers=transformers.__version__,
                  peft=peft.__version__, mode=plan['mode'], segments=[])
    if rank == 0:
        OUTPUT.mkdir()
    barrier()
    batches = Batches(source, rank, world, steps, plan['batch'], plan['micro'])
    net, network, opt, scheduler, scaler, size = make_model(source, local, steps)
    count = sum(p.numel() for p in parameters(net).values())
    initial = tensors_hash(parameters(net))
    check(len(set(collect(initial))) == 1, 'replicas differ before training')
    report.update(base=size, trainable=count, initial=initial)
    if rank == 0:
        print('Ready', size, 'base parameters', count, 'trainable', flush=True)
    torch.manual_seed(SEED + rank)
    network.train()
    if plan['mode'] == 'resume':
        path = resume or source / 'resume.safetensors'
        check(sha(path) == plan['checkpoint'], 'checkpoint was changed')
        step, identity = restore(path, net, opt, scheduler, scaler, contract, rank)
        check(len(set(collect(identity))) == 1, 'inconsistent restored weights or optimizer')
        report.update(resumed=identity, consumed=step * batches.batch)
        if resume:
            report.update(parent=os.environ['LAB_RESUME_JOB_ID'], checkpoint_sha=plan['checkpoint'])
            if rank == 0:
                print('Restored all ranks, next step', step + 1, flush=True)
    else:
        step = 0
        report['before'] = batches.evaluate(net)
        if rank == 0:
            print('Validation before', report['before'], flush=True)
    while step < steps:
        end = step + half
        part = segment(batches, network, opt, scheduler, scaler, step, end, local)
        params, metadata, identity = snapshot(net, opt, scheduler, scaler, end, contract)
        check(len(set(collect(identity))) == 1, 'worker model or optimizer diverged')
        part['identity'] = identity
        part['adapter'] = tensors_hash(parameters(net))
        part['lr'] = scheduler.get_last_lr()[0]
        check(part['adapter'] != initial, 'adapter did not change')
        report['segments'].append(part)
        if rank == 0:
            print('Step', end, 'loss', round(part['losses'][-1], 5),
                  'examples/s', round(part['stats']['examples_per_second'], 2), flush=True)
        if plan['mode'] == 'interrupt':
            path = OUTPUT / 'checkpoint.safetensors'
            report['checkpoint'] = persist(path, params, metadata, identity, rank)
            save_report(report, rank)
            if rank == 0:
                print('CHECKPOINT DURABLE', end, report['checkpoint'], flush=True)
            # The QA controller cancels this *running* task via the normal API.
            # A missed signal must never continue consuming the grant indefinitely.
            time.sleep(55)
            raise RuntimeError('no cancellation received')
        step = end
    report['after'] = batches.evaluate(net)
    if plan['mode'] == 'complete' and world > 1:
        barrier()
        probe_start = clock()
        report['all_reduce'] = collective(count)
        report['probe'] = probe(batches, network, opt, scaler, local)
        report['diagnostic_seconds'] = clock() - probe_start
    if rank == 0:
        from safetensors.torch import save_file
        from peft import get_peft_model_state_dict
        adapter = {name: param.detach().cpu().contiguous()
                   for name, param in get_peft_model_state_dict(net, save_embedding_layers=False).items()}
        check(sum(t.numel() for t in adapter.values()) == count, 'incomplete export')
        save_file(adapter, str(OUTPUT / 'adapter_model.safetensors'), metadata={'format': 'pt'})
        config = net.peft_config['default']
        config.base_model_name_or_path = 'Qwen/Qwen2.5-0.5B-Instruct'
        config.inference_mode = True
        config.save_pretrained(OUTPUT)
        report['weights'] = tensors_hash(adapter)
        report['export'] = sha(OUTPUT / 'adapter_model.safetensors')
    save_report(report, rank)
    if rank == 0:
        print('PASS Qwen LoRA', report['after'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--resume', type=Path)
    args = parser.parse_args()
    plan = json.loads(Path('plan.json').read_text())
    with runtime(args.data, plan) as placement:
        execute(args.data, plan, *placement, resume=args.resume)
