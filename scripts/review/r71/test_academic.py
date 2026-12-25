"""Use synthetic directories. Never contact Keycloak or read lab account data."""
from pathlib import Path
import unittest
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

# Only the pure projection is needed. Keep the operator's live clients out
# of the offline check suite.
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r74'))
from academic import directory_rows, project, roster_rows


class AcademicNavigation(unittest.TestCase):
    def test_matches_only_enabled_members_and_emits_no_names(self):
        def person(index, status='active'):
            return {'subject': {'username': str(index), 'coder_user_id': str(UUID(int=index)), 'status': status}}

        def group(*numbers):
            return [dict(username=str(n), id='kc-' + str(n), enabled=n != 3) for n in numbers]

        rows = [person(n) for n in range(1, 6)] + [person(6, 'suspended')]
        actual = project(rows, dict(student=group(1, 3, 5, 6), teacher=group(2, 5, 7)))
        self.assertEqual(actual, {str(UUID(int=1)): 'student', str(UUID(int=2)): 'teacher',
                                  str(UUID(int=3)): 'none', str(UUID(int=4)): 'none',
                                  str(UUID(int=5)): 'both'})

    def test_multiple_pages_and_cleared_role(self):
        people = [{'subject': dict(username=str(n), coder_user_id=str(UUID(int=n)), status='active')}
                  for n in range(1, 207)]

        def portal(path):
            options = parse_qs(urlsplit(path).query)
            start = int(options.get('cursor', ['0+/='])[0].removesuffix('+/='))
            end = start + int(options['limit'][0])
            return dict(items=people[start:end], next_cursor=f'{end}+/=' if end < len(people) else None)

        def directory(verb, path):
            self.assertEqual(verb, 'GET')
            options = parse_qs(urlsplit(path).query)
            start = int(options['first'][0])
            # Upstream can impose a smaller maximum.
            end = min(205, start + min(50, int(options['max'][0])))
            return [dict(id=str(n), enabled=True, username=str(n)) for n in range(start + 1, end + 1)]

        roster = roster_rows(portal)
        self.assertEqual(roster, people)
        entries = project(roster, {'student': directory_rows(directory, '/members')})
        self.assertEqual(len(entries), 206)
        self.assertEqual(entries[str(UUID(int=205))], 'student')
        self.assertEqual(entries[str(UUID(int=206))], 'none')

    def test_incomplete_lists_never_replace_previous_roles(self):
        with self.assertRaisesRegex(ValueError, 'incomplete roster'):
            roster_rows(lambda _: dict(items=[{}], next_cursor='repeat'))
        with self.assertRaisesRegex(ValueError, 'repeated directory entry'):
            directory_rows(lambda *_: [dict(id='same')], '/members')
