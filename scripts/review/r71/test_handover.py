"""The distributable contains only reviewed packages and synthetic screenshots."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import Mock
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from handbook import printing, sources
import package_handover as package


class Handover(unittest.TestCase):
    revision = 'a' * 40
    groups = ['docs', 'ops', 'portal']
    flags = ['--browser']

    def setUp(self):
        local = TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.folder = Path(local.name)

    def test_only_exact_completed_scope_can_be_redistributed(self):
        record = dict(
            revision=self.revision, status='passed', groups=self.groups, flags=self.flags, version=1,
            started_utc='2026-12-01T16:07:42+00:00', duration_seconds=42.5,
        )
        target = self.folder / 'summary.json'

        def review(fields):
            target.write_text(json.dumps(record | fields))
            return sources.review(self.folder, self.revision, self.groups, self.flags)

        actual, date = review({})
        self.assertEqual(actual, record)
        self.assertEqual(date.isoformat(), '2026-12-02')
        for change in ({'groups': ['docs']}, {'flags': []}, {'revision': 'b' * 40}, {'status': 'interrupted'},
                       {'status': 'incomplete'}, {'duration_seconds': -1}, {'unrelated': 'do not distribute'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                review(change)

    def test_stale_changed_or_unlisted_images_are_not_distributed(self):
        folder = self.folder / 'local-check-fixture'
        folder.mkdir()
        file = folder / 'lab.png'
        file.write_bytes(b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\0\2\0\0\0\3\0\0\0\0IEND\xaeB\x60\x82')
        index = {str(file.relative_to(self.folder)): sha256(file.read_bytes()).hexdigest()}
        (self.folder / 'screenshots.json').write_text(json.dumps(dict(revision=self.revision, files=index)))
        with self.assertRaises(ValueError):
            sources.Screenshots(self.folder, 'c' * 40)
        reader = sources.Screenshots(self.folder, self.revision)
        self.assertEqual(reader.photo('lab')['width'], 2)
        extra = folder / 'other.png'
        extra.write_bytes(file.read_bytes())
        for name in ('other', '../lab'):
            with self.assertRaises(ValueError):
                reader.photo(name)
        file.write_bytes(b'different')
        with self.assertRaises(ValueError):
            reader.photo('lab')
        file.unlink()
        file.symlink_to(extra)
        with self.assertRaises(ValueError):
            reader.photo('lab')

    def test_printing_only_removes_radicals_aliased_to_a_unified_ideograph(self):
        mapping = {ord('⻔'): 'door', ord('门'): 'door', ord('⾨'): 'distinct', ord('X'): 'latin'}
        unicode_map = Mock(cmap=mapping.copy())
        other = Mock(cmap=mapping.copy())
        other.isUnicode.return_value = False
        font = Mock()
        font.getBestCmap.return_value = mapping
        font.__getitem__ = Mock(return_value=Mock(tables=[unicode_map, other]))
        printing.remove_radical_aliases(font)
        self.assertEqual(other.cmap, mapping)
        self.assertEqual(unicode_map.cmap, {c: name for c, name in mapping.items() if c != ord('⻔')})

    def test_pdf_requires_searchable_headings_and_the_correct_action(self):
        urls = {'training': 'https://portal.example/lab/training', 'home': 'https://portal.example/lab/'}
        spec = {'title': '恢复训练', 'link': 'training'}
        link = Mock()
        page = Mock()
        page.get.return_value = [link]
        link.get_object.return_value = {'/A': {'/URI': urls['training']}}
        page.extract_text.return_value = '实验室门户\n恢复 训练　查看文件'
        printing.check_page(page, spec, urls)
        page.extract_text.return_value = '实验室门户\n恢复训练 查看⽂件'
        with self.assertRaisesRegex(ValueError, '搜索'):
            printing.check_page(page, spec, urls)
        page.extract_text.return_value = '实验室门户\n恢复训练'
        for url in [urls['home'], 'file:///private']:
            link.get_object.return_value = {'/A': {'/URI': url}}
            with self.assertRaisesRegex(ValueError, '入口'):
                printing.check_page(page, spec, urls)

    def test_only_locked_dependencies_and_known_filenames(self):
        file = self.folder / 'example-1.0-py3-none-any.whl'
        with ZipFile(file, 'x') as z:
            z.writestr('example.py', b'')
        lock = self.folder / 'test.lock'
        digest = sha256(file.read_bytes()).hexdigest()
        lock.write_text(f'example==1.0 --hash=sha256:{digest}\n')
        (self.folder / 'private.log').write_text('unrelated')
        wheels = sources.dependencies(self.folder, lock)
        data = package.archive(wheels, 'review-wheels/')
        with ZipFile(BytesIO(data)) as z:
            self.assertEqual(z.namelist(), ['review-wheels/' + file.name, 'review-wheels/SHA256SUMS'])
            self.assertEqual(z.read('review-wheels/SHA256SUMS').decode(), f'{digest}  {file.name}\n')
        file.write_bytes(b'damaged')
        with self.assertRaises(ValueError):
            sources.dependencies(self.folder, lock)
        file.unlink()
        with self.assertRaises(ValueError):
            sources.dependencies(self.folder, lock)

    def test_never_replace_existing_output(self):
        old = self.folder / 'handover.zip'
        old.write_bytes(b'prior')
        with self.assertRaises(ValueError):
            package.build(self.folder, self.folder, old)
        self.assertEqual(old.read_bytes(), b'prior')
