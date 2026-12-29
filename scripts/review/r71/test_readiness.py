"""No cluster or credentials are needed for these checks."""
from pathlib import Path
import sys
import unittest

OPS = Path(__file__).resolve().parents[2] / 'operations'
sys.path[:0] = [str(OPS / 'r71'), str(OPS)]
import readiness as check
import versions


class Prerequisites(unittest.TestCase):
    def test_pinned_release_order_and_downgrade(self):
        states = versions.STATES
        self.assertEqual(versions.transition('stable', 'daily'), 'lab-runtime')
        self.assertEqual(versions.transition('daily', 'workspace'), 'lab-runtime')
        self.assertEqual(versions.transition('daily-paused', 'paused'), 'lab-runtime')
        self.assertEqual(versions.transition('workspace', 'paused'), 'lab-policy')
        self.assertEqual(versions.transition('daily', 'daily-paused'), 'lab-policy')
        self.assertTrue(versions.requires_empty_roster(states['daily'], states['stable']))
        self.assertFalse(versions.requires_empty_roster(states['workspace'], states['daily']))
        self.assertFalse(versions.requires_empty_roster(states['workspace'], states['paused']))
        self.assertTrue(all(states[name].daily_homes and states[name].manages_students
                            for name in ('workspace', 'daily', 'paused', 'daily-paused')))
        with self.assertRaises(ValueError):
            versions.transition('workspace', 'daily-paused')
        self.assertTrue(versions.requires_empty_roster(states['student-api'], states['student-runtime']))
        with self.assertRaises(ValueError):
            versions.transition('daily', 'initial')
        self.assertEqual(versions.transition('workspace', 'gpu-runtime'), 'lab-runtime')
        self.assertEqual(versions.transition('gpu-runtime', 'gpu-api'), 'lab-policy')
        self.assertEqual(versions.transition('gpu', 'gpu-api'), 'lab-policy')
        self.assertEqual(versions.transition('gpu', 'gpu-paused'), 'lab-policy')
        self.assertEqual(versions.transition('gpu', 'web-off'), 'lab-runtime')
        self.assertEqual(versions.transition('web-off', 'web'), 'lab-runtime')
        self.assertEqual(versions.transition('web', 'web-off'), 'lab-runtime')
        self.assertEqual(versions.transition('dav', 'academic-initial'), 'lab-policy')
        self.assertEqual(versions.transition('academic-initial', 'academic'), 'lab-runtime')
        self.assertEqual(versions.transition('academic', 'academic-web-off'), 'lab-runtime')
        self.assertTrue(states['academic'].web and states['academic'].academic)
        self.assertTrue(states['academic-web-off'].dav_burst)
        self.assertFalse(states['academic-web-off'].web)
        self.assertEqual(versions.transition('academic', 'personal'), 'lab-runtime')
        self.assertEqual(versions.transition('personal', 'personal-web-off'), 'lab-runtime')
        self.assertTrue(states['personal'].web and states['personal'].academic)
        self.assertEqual(versions.transition('personal', 'members'), 'lab-policy')
        self.assertEqual(versions.transition('members', 'members-web-off'), 'lab-runtime')
        self.assertTrue(states['members'].academic and states['members'].members)
        self.assertFalse(states['personal'].members)
        self.assertEqual(versions.transition('members-v2', 'members-v2-web-off'), 'lab-runtime')
        for suffix in ('', '-web-off'):
            start, end = 'members' + suffix, 'members-v2' + suffix
            self.assertEqual(versions.transition(start, end), 'lab-policy')
            self.assertEqual(versions.transition(end, start), 'lab-policy')
            self.assertEqual(states[start].controller, states[end].controller)
            self.assertEqual(states[start].web, states[end].web)
            self.assertTrue(states[end].supports_students and states[end].academic and states[end].members)
            self.assertFalse(versions.requires_empty_roster(states[end], states[start]))
        with self.assertRaises(ValueError):
            versions.transition('members-v2', 'personal')
        self.assertEqual(versions.transition('members-v2','account-runtime'),'lab-runtime')
        self.assertEqual(versions.transition('account-runtime','account-pilot'),'lab-policy')
        self.assertTrue(states['account-pilot'].trial and states['account-pilot'].services)
        self.assertEqual(versions.transition('account-pilot','accounts'),'lab-policy')
        self.assertFalse(states['accounts'].trial)
        self.assertTrue(states['accounts'].members and states['accounts'].personal_views)
        self.assertEqual(versions.transition('accounts','accounts-web-off'),'lab-runtime')
        self.assertEqual(versions.transition('accounts', 'r87-runtime'), 'lab-runtime')
        self.assertEqual(versions.transition('r87-runtime', 'r87'), 'lab-policy')
        self.assertEqual(versions.transition('r87', 'r87-web-off'), 'lab-runtime')
        self.assertEqual(versions.transition('r88', 'r90'), 'lab-policy')
        self.assertEqual(versions.transition('r90', 'r90-web-off'), 'lab-runtime')
        self.assertTrue(states['r90'].independent_requests and states['r90'].per_task_training)
        self.assertFalse(states['r88'].independent_requests)
        self.assertTrue(states['r87-runtime'].project_volumes and not states['r87-runtime'].per_task_training)
        self.assertTrue(states['r87'].per_task_training and states['r87'].services)
        self.assertTrue(states['r87'].daily_homes and states['r87'].dav_burst)
        self.assertTrue(states['r87'].personal_views and states['r87'].manages_students)
        with self.assertRaises(ValueError):
            versions.transition('accounts', 'r87')
        with self.assertRaises(ValueError):
            versions.transition('account-runtime','accounts')
        self.assertTrue(states['personal'].personal_views and states['personal'].daily_homes)
        self.assertTrue(states['personal-web-off'].dav_burst)
        self.assertFalse(states['personal-web-off'].web or states['academic'].personal_views)
        self.assertFalse(states['web-off'].web)
        self.assertTrue(states['web'].web)
        with self.assertRaises(ValueError):
            versions.transition('gpu', 'web')
        self.assertFalse(versions.requires_empty_roster(states['gpu-runtime'], states['gpu-api']))
        with self.assertRaises(ValueError):
            versions.transition('gpu', 'workspace')
        with self.assertRaises(ValueError):
            versions.transition('daily-paused', 'gpu-runtime')
        self.assertEqual(set().union(*versions.EDGES), set(states))
        for left, right in versions.EDGES:
            before, after = states[left], states[right]
            self.assertEqual(sum([before.api != after.api, before.controller != after.controller,
                                  before.enabled != after.enabled, before.enrollment != after.enrollment,
                                  before.hardware != after.hardware, before.web != after.web,
                                  before.services and after.services and before.trial != after.trial]), 1)

    def test_placement_grant_follows_the_runtime_in_both_web_modes(self):
        for suffix in ('', '-web-off'):
            before, after = 'r250' + suffix, 'r256' + suffix
            self.assertFalse(versions.STATES[before].home_locations)
            self.assertTrue(versions.STATES[after].home_locations)
            self.assertEqual(versions.STATES[before].api, versions.STATES[after].api)
        self.assertEqual(versions.transition('r256', 'r250'), 'lab-runtime')
        with self.assertRaises(ValueError):
            versions.transition('r256-web-off', 'r250-web-off')
        self.assertTrue(versions.CURRENT.home_locations)

    def test_maintenance_steps_match_all_published_artifacts(self):
        previous = 'r90'
        for name, app, pin in versions.MAINTENANCE_RELEASES:
            self.assertEqual(versions.transition(previous, name), app)
            self.assertEqual(versions.transition(name, previous), app)
            self.assertEqual(versions.transition(name, name + '-web-off'), 'lab-runtime')
            self.assertEqual(versions.STATES[name].binary(app), pin)
            for state in (versions.STATES[name], versions.STATES[name + '-web-off']):
                self.assertTrue(state.independent_requests and state.per_task_training)
                self.assertTrue(state.services and state.managed_gpu_access)
                self.assertTrue(state.project_volumes and state.daily_homes)
            previous = name
        self.assertEqual(versions.CURRENT_STEP, previous)
        self.assertFalse(versions.STATES['r90'].managed_gpu_access)
        with self.assertRaises(ValueError):
            versions.transition('r88', 'r91')

    def test_invalid_updates_cannot_replace_or_relabel_old_states(self):
        before = dict(versions.STATES)
        pin = versions.Version('a' * 40, 'b' * 64)
        for update in [
            ('r92', 'lab-policy', versions.CURRENT.api),
            ('r92', 'lab-policy', versions.LEGACY_API),
            ('r92', 'lab-policy', versions.Version('short', 'b' * 64)),
            ('r92', 'lab-policy', versions.Version('a' * 40, 'short')),
            ('r90', 'lab-runtime', pin),
            ('r92', 'unknown', pin),
        ]:
            with self.subTest(step=update[0], service=update[1]), self.assertRaises(ValueError):
                versions.maintenance_path(versions.STATES, versions.CURRENT_STEP, [update])
        self.assertEqual(versions.STATES, before)

    def test_shared_home_policy(self):
        name = 'coder-home-daily'
        cron = dict(spec=dict(schedule='5 18 * * *'))
        job = dict(spec=dict(name=name, cron='5 18 * * *', groups=['coder-home'], retain=7,
                             task='backup-force-create', labels={'lab.example/purpose': name}))
        self.assertTrue(check.home_daily(job, cron).ok)
        self.assertFalse(check.home_daily(job, {}).ok)
        for key, value in [('retain', 14), ('groups', ['default']), ('name', 'other'), ('cron', '* * * * *')]:
            modified = {**job, 'spec': {**job['spec'], key: value}}
            self.assertFalse(check.home_daily(modified, cron).ok)
        self.assertFalse(check.home_daily(job, dict(spec={**cron['spec'], 'suspend': True})).ok)

    def test_missing_or_wrong_sc(self):
        self.assertFalse(check.home_class({}).ok)
        good = dict(provisioner='driver.longhorn.io', allowVolumeExpansion=True, volumeBindingMode='Immediate')
        self.assertTrue(check.home_class(good).ok)
        self.assertFalse(check.home_class({**good, 'allowVolumeExpansion': False}).ok)

    def test_cache_requires_exact_digest_on_each_worker(self):
        image = 'example/cpu@sha256:' + 'a' * 64
        nodes = [dict(metadata=dict(name=name, labels={'lab.example/role': 'compute'}), spec={},
                      status={'images': [{'names': [image]}]}) for name in check.COMPUTE]
        self.assertTrue(check.initializer(nodes, image).ok)
        self.assertFalse(check.initializer(nodes, image[:-1] + 'b').ok)
        nodes[0]['status']['images'] = []
        self.assertFalse(check.initializer(nodes, image).ok)
        nodes[0]['status'] = nodes[1]['status']
        nodes[0]['spec']['unschedulable'] = True
        self.assertFalse(check.initializer(nodes, image).ok)

    def test_live_endpoint_must_match_package_service_and_port(self):
        slice_ = dict(metadata={'labels': {'kubernetes.io/service-name': check.INDEX}},
                      ports=[dict(port=8443)], endpoints=[dict(conditions={'ready': True})])
        self.assertTrue(check.index_ready([slice_]).ok)
        self.assertFalse(check.index_ready([dict(slice_, ports=[dict(port=443)])]).ok)
        self.assertFalse(check.index_ready([dict(slice_, metadata={'labels': {}})]).ok)
        slice_['endpoints'][0]['conditions']['terminating'] = True
        self.assertFalse(check.index_ready([slice_]).ok)

    def test_no_adding_free_bytes_across_volumes(self):
        disk = dict(conditions=[dict(type=condition, status='True') for condition in ('Ready', 'Schedulable')],
                    storageMaximum=120 << 30, storageReserved=10 << 30, storageAvailable=110 << 30,
                    storageScheduled=80 << 30)
        nodes = [dict(metadata=dict(name=name),
                      spec=dict(allowScheduling=True, disks={'ssd': {'allowScheduling': True}}),
                      status=dict(diskStatus={'ssd': disk.copy()})) for name in check.COMPUTE]
        self.assertFalse(check.home_disks(nodes).ok)
        nodes[0]['status']['diskStatus']['ssd']['storageScheduled'] = 60 << 30
        self.assertTrue(check.home_disks(nodes).ok)
        nodes[0]['spec']['disks']['ssd']['allowScheduling'] = False
        self.assertFalse(check.home_disks(nodes).ok)


if __name__ == '__main__':
    unittest.main()
