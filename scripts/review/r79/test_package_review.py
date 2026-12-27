"""Select the intended offline operator before running any installed entrypoint."""

from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import package as review


class PackageReview(unittest.TestCase):
    @patch.object(review.subprocess, 'check_output', return_value='c' * 40 + '\n')
    def test_development_does_not_claim_the_deployed_inventory(self, output):
        with patch.object(review.subprocess, 'run') as ancestry:
            self.assertEqual(review.source(False), ('c' * 40, None))
            ancestry.assert_not_called()
        self.assertIn('HEAD^{commit}', output.call_args.args[0])

    @patch.object(review.subprocess, 'check_output', return_value='d' * 40 + '\n')
    def test_pinned_selects_both_the_revision_and_inventory(self, _):
        pins = review.versions
        with patch.object(review.subprocess, 'run') as ancestry:
            ancestry.return_value.returncode = 0
            self.assertEqual(review.source(True), (pins.STUDENT_OPERATOR, pins.STUDENT_INVENTORY))
            self.assertEqual(
                ancestry.call_args.args[0],
                ['git', 'merge-base', '--is-ancestor', pins.STUDENT_OPERATOR, 'd' * 40],
            )
            for code in (1, 128):
                ancestry.return_value.returncode = code
                with self.assertRaisesRegex(RuntimeError, '分支和克隆深度'):
                    review.source(True)

    def test_archive_without_git_metadata_does_not_substitute_checkout_files(self):
        with patch.object(
            review.subprocess, 'check_output', side_effect=subprocess.CalledProcessError(128, 'git')
        ):
            with self.assertRaisesRegex(RuntimeError, '需要 Git 仓库'):
                review.source(True)

    def test_unexpected_published_digest_stops_before_the_operator_runs(self):
        with (
            patch.object(review.package, 'materialize', return_value={}),
            patch.object(review.package, 'assemble', return_value='e' * 64),
            patch.object(review.subprocess, 'check_output') as launch,
        ):
            with self.assertRaisesRegex(RuntimeError, '发布清单不符'):
                review.verify('c' * 40, 'a' * 64)
            launch.assert_not_called()
