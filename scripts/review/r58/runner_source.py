"""Render the exact Job program from the pinned Runtime and its own module graph."""

import subprocess

from releases.build import GO, service_tree
from release_bundle import go_environment


def runner_source(revision):
    with service_tree('lab-runtime', revision) as module:
        return subprocess.check_output(
            [GO, 'run', './cmd/lab-training-review', '--runner'],
            cwd=module,
            timeout=90,
            text=True,
            env=go_environment(),
        )
