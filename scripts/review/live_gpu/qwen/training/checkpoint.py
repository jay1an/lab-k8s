"""Checkpoint only adapters, optimizer, scheduler, scaler and every rank's RNG.

The pre-trained tensors stay on the read-only input. No pickle is loaded.
"""
import hashlib
import json
import os

import torch
import torch.distributed as dist

from runtime import barrier, check, sha


def parameters(model):
    return {key: param for key, param in model.named_parameters() if param.requires_grad}


def all_states(cpu):
    if not dist.is_initialized():
        return [cpu]
    src = cpu.to('cuda')
    out = torch.empty(src.numel() * dist.get_world_size(), dtype=src.dtype, device='cuda')
    dist.all_gather_into_tensor(out, src)
    return list(out.cpu().chunk(dist.get_world_size()))


def tensors_hash(tensors):
    digest = hashlib.sha256()
    for name, value in sorted(tensors.items()):
        digest.update(f'{name} {value.dtype} {list(value.shape)}\n'.encode())
        digest.update(value.detach().cpu().contiguous().numpy().tobytes())
    return digest.hexdigest()


def snapshot(model, opt, scheduler, scaler, step, contract):
    trainable = parameters(model)
    tensors = {}
    for name, param in trainable.items():
        tensors['model.' + name] = param.detach().cpu()
        state = opt.state[param]
        check(set(state) == {'step', 'exp_avg', 'exp_avg_sq'} and state['step'].item() == step,
              'unexpected optimizer state or skipped step')
        for k, v in state.items():
            tensors[k + '.' + name] = v.cpu()
    for label, state in [('gpu', torch.cuda.get_rng_state()), ('cpu', torch.get_rng_state())]:
        for i, value in enumerate(all_states(state)):
            tensors[f'rng.{i}.{label}'] = value
    header = dict(step=step, contract=contract, groups=opt.state_dict()['param_groups'],
                  scheduler=scheduler.state_dict(), scaler=scaler.state_dict())
    metadata = json.dumps(header, sort_keys=True, allow_nan=False, separators=(',', ':'))
    identity = hashlib.sha256((metadata + tensors_hash(tensors)).encode()).hexdigest()
    return tensors, metadata, identity


def persist(path, tensors, metadata, identity, rank):
    from safetensors.torch import save_file

    if rank == 0:
        tmp = path.with_suffix('.part')
        check(not path.exists() and not tmp.exists(), 'output exists')
        save_file(tensors, str(tmp), metadata={'state': metadata, 'identity': identity})
        with tmp.open('rb') as f:
            os.fsync(f.fileno())
        os.replace(tmp, path)
    barrier()
    return sha(path)


def restore(path, model, opt, scheduler, scaler, expected, rank):
    from safetensors import safe_open

    with safe_open(path, framework='pt', device='cpu') as f:
        state = json.loads(f.metadata()['state'])
        identity = f.metadata()['identity']
        check(state['contract'] == expected and state['step'] == expected['steps'] // 2,
              'incompatible model, data, batch, training script or topology')
        current = opt.state_dict()['param_groups']
        check(len(current) == 1 and current[0]['params'] == state['groups'][0]['params'],
              'incompatible optimizer layout')
        slots = {}
        with torch.no_grad():
            for i, (name, p) in enumerate(parameters(model).items()):
                w = f.get_tensor('model.' + name)
                check(w.dtype == p.dtype and w.shape == p.shape, 'incompatible adapter')
                p.copy_(w)
                slots[i] = {k: f.get_tensor(k + '.' + name) for k in ('step', 'exp_avg', 'exp_avg_sq')}
        opt.load_state_dict(dict(param_groups=state['groups'], state=slots))
        scheduler.load_state_dict(state['scheduler'])
        scaler.load_state_dict(state['scaler'])
        torch.set_rng_state(f.get_tensor(f'rng.{rank}.cpu'))
        torch.cuda.set_rng_state(f.get_tensor(f'rng.{rank}.gpu'))
    _, _, actual = snapshot(model, opt, scheduler, scaler, state['step'], expected)
    check(identity == actual, 'inexact checkpoint restore')
    return state['step'], identity
