"""Causal-LM instruction tuning on labelled AFQMC pairs, one answer token."""
import contextlib
import json
import math

import torch
import torch.distributed as dist
import torch.nn.functional as F

from checkpoint import parameters
from runtime import check

GLOBAL_BATCH = 32
LORA_RANK = 8
SEED = 283


def make_model(root, device, steps):
    from peft import LoraConfig, TaskType, get_peft_model
    from transformers import Qwen2ForCausalLM

    base = Qwen2ForCausalLM.from_pretrained(
        root, local_files_only=True, use_safetensors=True, dtype=torch.float16,
        device_map={'': device}, attn_implementation='sdpa',
    )
    base.config.use_cache = False
    base_count = sum(p.numel() for p in base.parameters())
    adapter = LoraConfig(task_type=TaskType.CAUSAL_LM, r=LORA_RANK, lora_alpha=2 * LORA_RANK,
                         lora_dropout=0.05, target_modules=['q_proj', 'v_proj'], bias='none')
    net = get_peft_model(base, adapter)
    trainable = parameters(net)
    check(len(trainable) == 24 * 2 * 2 and all('lora_' in n and p.dtype == torch.float32
          for n, p in trainable.items()), 'expected only FP32 LoRA on Q and V in all 24 layers')
    wrapped = torch.nn.parallel.DistributedDataParallel(net, device_ids=[device], broadcast_buffers=False,
                                                       gradient_as_bucket_view=True) if dist.is_initialized() else net
    opt = torch.optim.AdamW(trainable.values(), lr=0.0002, weight_decay=0.01, foreach=True)

    def factor(step):
        if step < 6:
            return (step + 1) / 6
        return 0.1 + 0.9 * (1 + math.cos(math.pi * (step - 6) / (steps - 6))) / 2

    scheduler = torch.optim.lr_scheduler.LambdaLR(opt, factor)
    scaler = torch.amp.GradScaler('cuda', init_scale=32)
    return net, wrapped, opt, scheduler, scaler, base_count


class Batches:
    def __init__(self, root, rank, world, steps, micro):
        data = json.loads((root / 'pairs.json').read_text())
        self.width = data['width']
        self.answer_ids = torch.tensor(data['labels'], device='cuda')
        check(micro in (8, 16, 32), 'unsupported microbatch')
        self.microsteps = GLOBAL_BATCH // (micro * world)
        check(self.width == 96 and self.microsteps * world * micro == GLOBAL_BATCH and
              len(data['train']) >= GLOBAL_BATCH * steps, 'unexpected batch shape')
        self.lengths = [len(row[1]) for row in data['train']]
        self.train = self._split(data['train'][:steps * GLOBAL_BATCH], rank, world, data['pad'], micro)
        self.valid = self._split(data['validation'], rank, world, data['pad'], 8)

    def _split(self, rows, rank, world, pad, chunk):
        def tensor(values):
            return torch.tensor(values, dtype=torch.long, device='cuda')

        check(len(rows) % GLOBAL_BATCH == 0, 'incomplete batch')
        group = GLOBAL_BATCH // world
        local = [row for i, row in enumerate(rows) if i % GLOBAL_BATCH // group == rank]
        tokens = tensor([[pad] * (self.width - len(row)) + row for _, row, _ in local])
        mask = (tokens != pad).long()
        labels = tensor([label for _, _, label in local])
        return list(zip(*(t.split(chunk) for t in (tokens, mask, labels))))

    def loss(self, network, batch):
        tokens, mask, gold = batch
        # Left padding keeps each answer in the same final position.
        # Train against the full vocabulary. The two-choice score is for
        # evaluation only and does not change the softmax denominator.
        with torch.autocast('cuda', dtype=torch.float16):
            output = network(input_ids=tokens, attention_mask=mask,
                             logits_to_keep=1, use_cache=False)
        logits = output.logits[:, -1].float()
        return F.cross_entropy(logits, self.answer_ids[gold]), logits

    def gradients(self, network, scaler, step, sync=True):
        losses = []
        start = step * self.microsteps
        for i, batch in enumerate(self.train[start:start + self.microsteps]):
            reduce = sync and i == self.microsteps - 1
            guard = network.no_sync() if dist.is_initialized() and not reduce else contextlib.nullcontext()
            with guard:
                loss, _ = self.loss(network, batch)
                losses.append(loss.detach())
                scaler.scale(loss / self.microsteps).backward()
        return torch.stack(losses).mean()

    @torch.no_grad()
    def evaluate(self, net):
        net.eval()
        stats = torch.zeros(4, device='cuda', dtype=torch.float64)
        for batch in self.valid:
            loss, logits = self.loss(net, batch)
            gold = batch[-1]
            stats[0] += loss * len(gold)
            stats[1] += (logits.index_select(1, self.answer_ids).argmax(dim=-1) == gold).sum()
            stats[2] += (logits.argmax(dim=-1) == self.answer_ids[gold]).sum()
            stats[3] += len(gold)
        if dist.is_initialized():
            dist.all_reduce(stats)
        net.train()
        loss, correct, exact, n = stats.tolist()
        check(n == 512 and math.isfinite(loss), 'validation coverage')
        return dict(count=int(n), loss=loss/n, choice_accuracy=correct/n, exact_accuracy=exact/n)
