"""Prepare the offline, read-only input for the Qwen GPU acceptance run.

This process runs on the coordinator. Only public data and verified wheels
are used. It never unpickles a model or executes code from the model repo.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
MODEL = 'Qwen/Qwen2.5-0.5B-Instruct'
REVISION = '7ae557604adf67be50417f59c2c2f167def9a775'
CORPUS = 'C-MTEB/AFQMC'
SPLIT_REVISION = 'b44c3b011063adb25877c13823db83bb193913c4'
MODEL_FILES = {
    'config.json': '18e18afcaccafade98daf13a54092927904649e1dd4eba8299ab717d5d94ff45',
    'tokenizer.json': 'c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539',
    'tokenizer_config.json': '5b5d4f65d0acd3b2d56a35b56d374a36cbc1c8fa5cf3b3febbbfabf22f359583',
    'model.safetensors': 'fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe',
    'LICENSE': '832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e',
}
SPLITS = {
    'train': ('f237911dbc019f4edc4965bb22802fcdffd55354551e68dfe3e3fe04bb13ab69', 4096),
    'validation': ('7895518d6908555c25680e854431c1e57d52ae31bf279561be944e7f844e9620', 512),
}
WIDTH = 96
PREFIX = ('<|im_start|>system\n你是一个中文语义匹配助手。<|im_end|>\n'
          '<|im_start|>user\n以下两句话意思相同吗？只回答是或否。\n')
SUFFIX = '<|im_end|>\n<|im_start|>assistant\n'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verified(path, expected):
    if not path.is_file() or path.is_symlink() or digest(path) != expected:
        raise ValueError(f'unexpected file or SHA-256 for {path.name}')
    return path


def encode(rows, tokenizer, size, used):
    # A stable, non-label-based order. Treat reversed pairs as duplicates
    # across splits. Discard long pairs rather than cropping a question.
    def order(row):
        return hashlib.sha256(f'R283/{row[0]}'.encode()).digest()

    selected, counts = [], Counter()
    for idx, first, second, label in sorted(rows, key=order):
        key = tuple(sorted((first.strip(), second.strip())))
        if label not in (0, 1) or key in used or counts[label] >= size // 2:
            continue
        if not key[0] or any('<|' in text for text in key):
            continue
        text = PREFIX + '甲：' + first + '\n乙：' + second + SUFFIX
        ids = tokenizer.encode(text, add_special_tokens=False).ids
        if len(ids) > WIDTH:
            continue
        selected.append([idx, ids, label])
        used.add(key)
        counts[label] += 1
        if len(selected) == size:
            return selected
    raise ValueError('not enough distinct labelled pairs')


def data(assets, corpus):
    import duckdb
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(assets / 'tokenizer.json'))
    labels = []
    for answer in ('否', '是'):
        (value,) = tokenizer.encode(answer, add_special_tokens=False).ids
        labels.append(value)
    payload = dict(model=MODEL, revision=REVISION, corpus=CORPUS, corpus_revision=SPLIT_REVISION,
                   labels=labels, pad=tokenizer.token_to_id('<|endoftext|>'), width=WIDTH)
    used = set()
    with duckdb.connect(':memory:', config={'threads': 1}) as db:
        for name, (sha, size) in SPLITS.items():
            (path,) = (corpus / 'data').glob(name + '-*.parquet')
            rows = db.execute('select idx, sentence1, sentence2, score from read_parquet(?)',
                              [str(verified(path, sha))]).fetchall()
            payload[name] = encode(rows, tokenizer, size, used)
            print(name, 'selected', size, 'non-padding prompt tokens',
                  sum(len(row[1]) for row in payload[name]))
    return payload


def prepare(root, corpus):
    assets = root / 'assets'
    for name, sha in MODEL_FILES.items():
        verified(assets / name, sha)
    lock = json.loads((HERE / 'wheels.json').read_text())
    output = root / 'prepared'
    output.mkdir(mode=0o700, exist_ok=True)
    with ZipFile(output / 'offline.zip', 'w', compression=ZIP_STORED) as archive:
        for name, sha in sorted(lock.items()):
            wheel = verified(root / 'wheels' / name, sha)
            archive.writestr(ZipInfo(name), wheel.read_bytes())
    dataset = data(assets, corpus)
    (output / 'pairs.json').write_text(json.dumps(dataset, separators=(',', ':')))
    files = {**MODEL_FILES, **{p.name: digest(p) for p in (output / 'offline.zip', output / 'pairs.json')}}
    (output / 'input.json').write_text(json.dumps(files, sort_keys=True, indent=2) + '\n')
    print('PASS fixed inputs', digest(output / 'input.json'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('corpus', type=Path)
    args = parser.parse_args()
    prepare(args.root, args.corpus)
