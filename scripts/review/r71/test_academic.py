"""Use synthetic directories. Never contact Keycloak or read lab account data."""
from pathlib import Path
import unittest
from uuid import UUID

# Only the pure projection is needed. Keep the operator's live clients out
# of the offline check suite.
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r74'))
from academic import project


class AcademicNavigation(unittest.TestCase):
    def test_matches_only_enabled_members_and_emits_no_names(self):
        def person(index, status='active'):
            return {'subject': {'username': str(index), 'coder_user_id': str(UUID(int=index)), 'status': status}}

        def group(*numbers):
            return [dict(username=str(n), id='kc-' + str(n), enabled=n != 3) for n in numbers]

        rows = [person(n) for n in range(1, 6)] + [person(6, 'suspended')]
        actual = project(rows, dict(student=group(1, 3, 5, 6), teacher=group(2, 5, 7)))
        self.assertEqual(actual, {str(UUID(int=1)): 'student', str(UUID(int=2)): 'teacher',
                                  str(UUID(int=5)): 'both'})
