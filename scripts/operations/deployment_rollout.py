"""Compare-and-swap for one Deployment, including a lost kubectl response.

Only the Deployment carries the operation ID. Pod templates and immutable
artifacts keep their original identities, so old clients and rollbacks work.
"""

from dataclasses import dataclass, field
import json
import secrets
import subprocess

OPERATION = 'lab.example/release-operation'


@dataclass(frozen=True)
class Revision:
    """Ignore status updates. A recreated object or another desired spec is a different revision."""

    uid: str
    generation: int
    operation: str | None
    template: dict = field(repr=False)
    has_annotations: bool = field(compare=False)
    resource_version: str = field(compare=False)

    @classmethod
    def parse(cls, reply):
        obj = json.loads(reply)
        meta = obj['metadata']
        if meta.get('deletionTimestamp'):
            raise RuntimeError('Deployment is being deleted')
        annotations = meta.get('annotations')
        return cls(
            meta['uid'],
            meta['generation'],
            (annotations or {}).get(OPERATION),
            obj['spec']['template'],
            annotations is not None,
            meta['resourceVersion'],
        )

    def patch(self, target, token):
        key = '/metadata/annotations/' + OPERATION.replace('/', '~1')
        tests = [
            dict(op='test', path='/metadata/uid', value=self.uid),
            dict(op='test', path='/metadata/generation', value=self.generation),
            dict(op='test', path='/spec/template', value=self.template),
        ]
        if self.operation is not None:
            tests.append(dict(op='test', path=key, value=self.operation))
        if not self.has_annotations:
            # Avoid replacing annotations added concurrently on the first release.
            tests.append(dict(op='test', path='/metadata/resourceVersion', value=self.resource_version))
            tests.append(dict(op='add', path='/metadata/annotations', value={}))
        return [
            *tests,
            dict(op='add', path=key, value=token),
            dict(op='replace', path='/spec/template', value=target),
        ]


class Deployment:
    def __init__(self, run, namespace, name):
        self.run = run
        self.namespace = namespace
        self.name = name

    def read(self):
        return Revision.parse(self.run('-n', self.namespace, 'get', 'deployment', self.name, '-o', 'json'))

    def _patch(self, operations, *, dry):
        reply = self.run(
            '-n',
            self.namespace,
            'patch',
            'deployment/' + self.name,
            '--type=json',
            '--patch-file=/dev/stdin',
            '--dry-run=' + ('server' if dry else 'none'),
            '-o',
            'json',
            obj=operations,
        )
        return Revision.parse(reply)

    def plan(self, before, template):
        # The server may default the template. Match its admitted result exactly,
        # even when the real request commits but its response never arrives.
        token = secrets.token_hex(16)
        operations = before.patch(template, token)
        planned = self._patch(operations, dry=True)
        if planned.uid != before.uid or planned.operation != token:
            raise RuntimeError('Deployment dry-run identity mismatch')
        return operations, planned

    def confirm(self, expected):
        if self.read() != expected:
            raise RuntimeError(f'{self.name} 发布状态已变化，停止自动操作并核对运行版本')

    def apply(self, operations, planned):
        try:
            actual = self._patch(operations, dry=False)
        except (OSError, RuntimeError, subprocess.SubprocessError, KeyError, ValueError, TypeError) as error:
            # Never retry an ambiguous write. A different operation that happened
            # to request the same Pod template must not inherit this verification.
            if self.read() != planned:
                error.add_note(f'{self.name} 未确认本次变更，请核对运行版本，未重复写入')
                raise
            print('发布回执缺失，已从集群确认本次变更', self.name)
        else:
            if actual != planned:
                raise RuntimeError('Deployment response differs from server dry-run')
        print(
            self.run('-n', self.namespace, 'rollout', 'status', 'deployment/' + self.name, '--timeout=155s')
        )
        self.confirm(planned)

    def deploy(self, before, after, check, *, dry=False, before_rollback=None):
        original = self.read()
        if original.template != before:
            raise RuntimeError('Deployment changed before release')
        operations, planned = self.plan(original, after)
        if dry:
            print('PASS server validation', self.name)
            return
        try:
            self.apply(operations, planned)
            check()
            self.confirm(planned)
        except BaseException as error:
            # Also handle an interrupt during the write. Do not roll back a new
            # generation, a replacement Deployment, or data the old binary cannot read.
            current = self.read()
            if current != planned:
                if current != original:
                    error.add_note(f'{self.name} 已被其他操作变更，未自动回退')
                raise
            if before_rollback is not None:
                before_rollback()
            reverse, restored = self.plan(current, original.template)
            if restored.template != original.template:
                raise RuntimeError('server cannot restore the original template')
            print('Rolling back', self.name)
            self.apply(reverse, restored)
            raise
