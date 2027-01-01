"""Test release records and transitions without touching Git, Kubernetes or credentials."""

import sys
import unittest
from dataclasses import replace
from io import StringIO
from itertools import product
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import release_plan
from releases import catalog, graph
from releases.catalog import POLICY, RUNTIME, Step, Version

HEADER = 'step,service,source,sha256\n'
LINE = f'r101,{POLICY},{"1" * 40},{"a" * 64}\n'


class RegistryTests(unittest.TestCase):
    def test_reject_partial_or_ambiguous_records(self):
        for bad in (
            '',
            HEADER,
            HEADER + '\n',
            'other,' + HEADER + LINE,
            HEADER + LINE + LINE,
            HEADER + LINE.replace('r101', 'r101-web-off'),
            HEADER + LINE.replace(POLICY, 'unknown'),
            HEADER + LINE.replace('a' * 64, 'a' * 63),
            HEADER + LINE.replace('1' * 40, 'g' * 40),
            HEADER + LINE.strip() + ',extra\n',
            HEADER + LINE + LINE.replace('r101', 'r102'),
            HEADER + LINE + LINE.replace('a' * 64, 'b' * 64),
        ):
            with self.subTest(row=bad[:50]), self.assertRaises(ValueError):
                catalog.read_steps(StringIO(bad))

    def test_explicit_order_and_distinct_builds_of_one_commit(self):
        text = (
            HEADER
            + LINE.replace('r101', 'r101a').replace(POLICY, RUNTIME).replace('a' * 64, 'b' * 64)
            + LINE
        )
        a, b = catalog.read_steps(StringIO(text))
        self.assertEqual((a.name, b.name), ('r101a', 'r101'))
        self.assertEqual(a.version.source, b.version.source)
        self.assertNotEqual(a.version.digest, b.version.digest)

    def test_reject_feature_threshold_for_wrong_service(self):
        with self.assertRaises(ValueError):
            catalog.since('r284a', POLICY)

    def test_disconnected_or_redundant_paths(self):
        test = {n: graph.STATES[n] for n in ('initial', 'runtime', 'policy', 'enabled')}
        unconnected = [('initial', 'runtime'), ('policy', 'enabled')]
        for paths in (
            unconnected,
            [('initial', 'policy')],
            [('runtime', 'missing')],
            [('initial', 'runtime', 'initial')],
            [('initial',)],
        ):
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                graph.validate_paths(test, paths)

    def test_all_nonadjacent_transitions_rejected(self):
        for left, right in product(graph.STATES, repeat=2):
            if (left, right) in graph.FORWARD or (right, left) in graph.FORWARD:
                self.assertIn(graph.transition(left, right), (POLICY, RUNTIME))
                continue
            with self.assertRaises(ValueError):
                graph.transition(left, right)

    def test_single_record_extends_only_one_service_and_web_switch(self):
        new = Step('r9999z', RUNTIME, Version('a' * 40, '1' * 64))
        previous = graph.CURRENT_STEP
        stages, edges, final = graph.maintenance_path(graph.STATES, previous, [new])
        self.assertEqual(set(stages) - graph.STATES.keys(), {new.name, new.name + '-web-off'})
        self.assertEqual(stages[final], replace(graph.CURRENT, controller=new.version))
        self.assertEqual(stages[final + '-web-off'], replace(stages[final], web=False))
        self.assertEqual(edges, ((previous, final, final + '-web-off'),))
        self.assertNotIn(new.name, graph.STATES)


class PlanTests(unittest.TestCase):
    def test_neighbors_are_not_inferred_from_stage_numbers(self):
        current = graph.CURRENT_STEP
        listing = list(release_plan.neighbors(current))
        direct = {line.split()[2] for line in listing}
        self.assertEqual(direct, {graph.MAINTENANCE_PATHS[-1][0], current + '-web-off'})
        with self.assertRaises(ValueError):
            list(release_plan.neighbors('unknown'))

    def test_schema_only_when_the_destination_checks_resource_templates(self):
        for origin in graph.STATES:
            for line in release_plan.neighbors(origin):
                destination = graph.STATES[line.split()[2]]
                self.assertEqual('资源表' in line, destination.resource_templates)
                if destination.resource_templates:
                    self.assertTrue(line.endswith(f'资源表 {destination.resource_schema:04d}'))

    def test_malformed_or_duplicate_candidate_stops_before_compilation(self):
        with patch.object(release_plan.build, 'compile_program') as compile_:
            for name, app, src in [
                ('bad', RUNTIME, '1' * 40),
                ('r9000', POLICY, 'unknown'),
                (graph.CURRENT_STEP, RUNTIME, '2' * 40),
            ]:
                with self.assertRaises(ValueError):
                    release_plan.candidate(name, app, src)
        compile_.assert_not_called()

    def test_prepare_record_from_one_pinned_input(self):
        revision = 'a' * 40
        with (
            patch.object(release_plan.subprocess, 'run') as ancestry,
            patch.object(
                release_plan.build, 'compile_program', return_value=b'pure offline build'
            ) as compile_,
        ):
            ancestry.return_value.returncode = 1
            with self.assertRaises(ValueError):
                release_plan.candidate('r9999', POLICY, revision)
            compile_.assert_not_called()
            ancestry.return_value.returncode = 0
            row = release_plan.candidate('r9999', POLICY, revision)
            compile_.assert_called_once_with(POLICY, revision)
        (candidate,) = catalog.read_steps(StringIO(HEADER + row))
        self.assertEqual(candidate.version.source, revision)
        self.assertEqual(candidate.service, POLICY)
        self.assertNotIn(candidate.name, graph.STATES)


if __name__ == '__main__':
    unittest.main()
