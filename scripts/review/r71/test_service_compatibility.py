"""Exercise release decisions using only aggregate output, never a live connection."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import policy_summary
from r71 import service_compatibility as rules
from r71.versions import STATES


class ServiceUpgrade(unittest.TestCase):
    def setUp(self):
        self.state = {'version': 39, 'busy': False, 'new_settings': False, 'paired': False}
        self.can_leave_enrollment = True
        self.views = False
        self.names = dict(valid=True, changed=False)
        self.templates = dict(valid=True, required=False)
        self.credits = dict(valid=True, open=False, added=False)
        self.history = True
        self.resume_schema = True

    def query(self, *args):
        self.assertEqual(args[:-1], policy_summary.READ)
        sql = args[-1]
        self.assertTrue(sql.startswith('BEGIN READ ONLY;') and sql.endswith('ROLLBACK;'))
        if 'pg_get_viewdef' in sql:
            self.assertGreaterEqual(self.state['version'], 44)
            return 'true'
        if 'registration_template_version' in sql:
            self.assertGreaterEqual(self.state['version'], 45)
            return json.dumps(self.templates)
        if 'training_resume_receipt' in sql:
            self.assertEqual(self.state['version'], 50)
            return json.dumps(self.resume_schema)
        if 'training_allocations' in sql:
            self.assertIn(self.state['version'], (49, 50))
            return 'true'
        if "spec->>'node_count'" in sql:
            return json.dumps(self.empty_groups)
        if 'gpu_credit_runs' in sql:
            self.assertGreaterEqual(self.state['version'], 46)
            return json.dumps(self.credits)
        if 'gpu_history_cursor' in sql:
            self.assertIn(self.state['version'], (47, 48, 49, 50))
            return json.dumps(self.history)
        if 'retained_pin' in sql:
            self.assertIn(self.state['version'], (48, 49, 50))
            return 'true'
        if "origin='pilot'" in sql:
            return json.dumps(self.edited)
        if 'student_enrollments' in sql:
            self.assertIn('EXISTS (SELECT FROM subjects)', sql)
            self.assertIn('NOT EXISTS (SELECT FROM student_enrollments)', sql)
            return json.dumps(self.can_leave_enrollment)
        if 'pg_index' in sql:
            return json.dumps(self.state['version'] in range(42, 51))
        if 'pg_attribute' in sql:
            self.assertGreaterEqual(self.state['version'], 43)
            return json.dumps(self.names)
        if 'student_project_views' in sql:
            self.assertGreaterEqual(self.state['version'], 41)
            return json.dumps(self.views)
        return json.dumps(self.state)

    def move(self, source='r87-runtime', target='r87'):
        rules.check_move(self.query, STATES[source], STATES[target])

    def test_enrollment_guard_checks_all_users_on_explicit_and_automatic_rollback(self):
        for start, previous in [('daily', 'stable'), ('student-api', 'student-runtime')]:
            with self.subTest(source=start):
                self.can_leave_enrollment = True
                self.move(start, previous)
                for result in (False, None, 1, 'true', {}):
                    self.can_leave_enrollment = result
                    with self.assertRaisesRegex(RuntimeError, 'enrolled'):
                        self.move(start, previous)
                    self.move(previous, start)  # Forward transition keeps managed accounts.

    def test_enrollment_guard_skips_flag_changes_and_compatible_versions(self):
        for start, target in [('daily', 'daily-paused'), ('workspace', 'daily')]:
            rules.check_move(lambda *_: self.fail('unexpected query'), STATES[start], STATES[target])

    def test_partial_migration_can_resume(self):
        for version in range(39, 51):
            self.state['version'] = version
            self.move()
            self.move('r87', 'r87-runtime')
        self.state['version'] = 51
        with self.assertRaisesRegex(RuntimeError, 'schema'):
            self.move()

    def test_resume_selection_on_existing_schema(self):
        self.state['version'] = 50
        for old, new in [('r284b', 'r285'), ('r285', 'r286'), ('r286', 'r287')]:
            self.assertEqual(STATES[new].resource_schema, 50)
            self.assertTrue(STATES[new].resume_controller and STATES[new].resume_training)
            self.move(old, new)
            self.move(new, old)
            self.state['busy'] = True
            with self.assertRaisesRegex(RuntimeError, 'finish pending'):
                self.move(old, new)
            self.state['busy'] = False

    def test_resume_controller_and_drained_rollback(self):
        before, controller, after = (STATES[name] for name in ('r282', 'r284a', 'r284'))
        self.assertEqual(before.api, controller.api)
        self.assertFalse(controller.resume_training)
        self.assertTrue(controller.resume_controller)
        self.assertTrue(after.resume_training)
        self.assertEqual(after.resource_schema, 50)
        self.state['version'] = 49
        self.move('r282', 'r284a')
        self.move('r284a', 'r284')
        self.move('r284', 'r284a')  # Recover before the migration committed.
        self.state['version'] = 50
        self.resume_schema = False
        with self.assertRaisesRegex(RuntimeError, 'checkpoint schema'):
            self.move('r284a', 'r284')
        self.resume_schema = True
        self.assertEqual(after.api, STATES['r284b'].api)
        self.assertTrue(STATES['r284b'].resume_controller)
        self.move('r284', 'r284b')
        self.move('r284b', 'r284')
        for old, new in [('r284', 'r284a'), ('r284a', 'r282')]:
            self.state['busy'] = True
            with self.assertRaisesRegex(RuntimeError, 'finish pending'):
                self.move(old, new)
            self.state['busy'] = False
            self.move(old, new)

    def test_pair_evidence_receiver_precedes_the_writer(self):
        self.state['version'] = 49
        self.assertEqual(STATES['r280'].controller, STATES['r282a'].controller)
        self.assertEqual(STATES['r282a'].api, STATES['r282'].api)
        for old, new in [('r280', 'r282a'), ('r282a', 'r282')]:
            self.move(old, new)
            self.move(new, old)

    def test_rollback_must_preserve_distributed_receipts(self):
        self.state['version'] = 48
        self.move('r277', 'r279a')
        self.move('r279a', 'r279')
        self.state['version'] = 49
        self.empty_groups = True
        self.move('r279', 'r279a')
        self.empty_groups = False
        with self.assertRaisesRegex(RuntimeError, 'distributed records'):
            self.move('r279', 'r279a')

    def test_upgrade_requires_receipts_and_must_not_restore_revoked_pilots(self):
        self.state['version']=47
        self.move('r274','r277a')
        with self.assertRaisesRegex(RuntimeError,'training bindings'):
            self.move('r277a','r277')
        self.state['version']=48
        self.edited=False
        self.move('r277a','r277')
        self.move('r277','r277a')
        self.edited=True
        with self.assertRaisesRegex(RuntimeError,'old training rights'):
            self.move('r277','r277a')

    def test_template_rollout_and_ordered_recovery(self):
        for version in range(43, 51):
            self.state['version'] = version
            self.move('r259', 'r269')
            self.move('r269', 'r259')
            if version < 46:
                with self.assertRaisesRegex(RuntimeError, 'complete resource'):
                    self.move('r269', 'r270')
        self.templates['required'] = True
        self.move('r269', 'r270')
        self.move('r270', 'r269')
        with self.assertRaisesRegex(RuntimeError, 'keep the current API'):
            self.move('r269', 'r259')

    def test_history_is_additive_and_does_not_replace_simulation_checks(self):
        for version in (46, 47):
            self.state['version'] = version
            self.move('r272', 'r274')
            self.move('r274', 'r272')
        self.history = False
        with self.assertRaisesRegex(RuntimeError, 'history schema'):
            self.move('r272', 'r274')
        self.history = True
        self.credits['valid'] = False
        with self.assertRaisesRegex(RuntimeError, 'simulation schema'):
            self.move('r272', 'r274')

    def test_rollback_must_honor_custom_profiles_and_outstanding_runs(self):
        self.state['version'] = 46
        self.move('r259', 'r258')
        for values, field in ((self.templates, 'required'), (self.credits, 'open'), (self.credits, 'added')):
            values[field] = True
            with self.assertRaisesRegex(RuntimeError, 'keep the current API'):
                self.move('r259', 'r258')
            values[field] = False
        self.credits['valid'] = False
        with self.assertRaisesRegex(RuntimeError, 'simulation schema'):
            self.move('r259', 'r258')

    def test_schema_change_and_recovery(self):
        self.state.update(version=42, paired=True)
        self.move('r91', 'r95')
        self.move('r95', 'r91')  # interrupted before schema 43
        self.state.update(version=43)
        self.move('r91', 'r95')
        self.move('r95', 'r91')
        self.names.update(changed=True)
        self.move('r91', 'r95')
        with self.assertRaisesRegex(RuntimeError, 'member names'):
            self.move('r95', 'r91')

    def test_corrected_or_pending_names_block_an_old_api(self):
        self.state['version'] = 43
        self.move('r91', 'r90')
        self.names.update(changed=True)
        with self.assertRaisesRegex(RuntimeError, 'member names'):
            self.move('r91', 'r90')
        self.names.update(valid=False)
        with self.assertRaisesRegex(RuntimeError, 'schema'):
            self.move('r91', 'r90')

    def test_member_name_action_requires_an_active_account_and_revision(self):
        rules.verify_member_rows([dict(stage='waiting', name_revision=1), dict(stage='incomplete')])
        for row in [dict(stage='incomplete', name_revision=1), dict(stage='linked'),
                    dict(stage='linked', name_revision=True), dict(stage='waiting', name_revision=0)]:
            with self.assertRaises(RuntimeError):
                rules.verify_member_rows([row])

    def test_pending_decisions_block_rollback_but_not_upgrade(self):
        with self.assertRaisesRegex(RuntimeError, 'schema'):
            self.move('r88', 'r90')
        self.state.update(version=41, new_settings=True)
        self.move('r88', 'r90')
        with self.assertRaisesRegex(RuntimeError, 'index'):
            rules.verify_requests(self.query)
        self.state.update(version=42, paired=True)
        rules.verify_requests(self.query)
        self.move('r88', 'r90')
        self.move('r90', 'r90-web-off')
        with self.assertRaisesRegex(RuntimeError, 'paired'):
            self.move('r90', 'r88')
        self.state.update(paired=False)
        self.move('r90', 'r88')

    def test_same_schema_releases_preserve_both_request_types(self):
        self.state.update(version=41)
        with self.assertRaisesRegex(RuntimeError, 'index'):
            self.move('r90', 'r91')
        self.state.update(version=42, paired=True, new_settings=True)
        self.move('r90', 'r91')
        self.move('r91', 'r90')
        self.state.update(busy=True)
        with self.assertRaisesRegex(RuntimeError, 'pending'):
            self.move('r90', 'r91')

    def test_any_pending_job_including_users_not_in_qa_set(self):
        self.state['busy'] = True
        with self.assertRaisesRegex(RuntimeError, 'pending'):
            self.move()
        self.move('r87', 'r87-web-off')

    def test_runtime_refresh_waits_for_busy_users_but_keeps_new_capabilities(self):
        self.state.update(version=41, new_settings=True)
        self.views = True
        for source, target in (('r87', 'r88'), ('r88', 'r87')):
            self.state['busy'] = True
            with self.assertRaisesRegex(RuntimeError, 'pending'):
                self.move(source, target)
            self.state['busy'] = False
            self.move(source, target)

    def test_no_downgrade_with_new_data(self):
        self.state.update(version=41, new_settings=True)
        with self.assertRaisesRegex(RuntimeError, 'keep'):
            self.move('r87', 'r87-runtime')
        self.state['new_settings'] = False
        self.views = True
        for pair in (('r87', 'r87-runtime'), ('r87-runtime', 'accounts')):
            with self.assertRaisesRegex(RuntimeError, 'keep'):
                self.move(*pair)

    def test_server_catalog_and_activity(self):
        row = {'activity': {'workspace': False, 'training': 'queued', 'gpu_held': False}, 'busy': True}
        response = {'catalog': json.loads(rules.CATALOG.read_bytes()), 'students': [row]}
        rules.verify_directory(response)
        row['busy'] = False
        with self.assertRaisesRegex(RuntimeError, 'busy'):
            rules.verify_directory(response)
        response['catalog']['gpu_choices'].pop()
        with self.assertRaisesRegex(RuntimeError, 'choices'):
            rules.verify_directory(response)


if __name__ == '__main__':
    unittest.main()
