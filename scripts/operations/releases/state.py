"""Match a running binary to supported contracts, independent of its deployment flags."""

from dataclasses import dataclass

from . import pins as early
from .catalog import POLICY, RUNTIME, Version, since

# Add a threshold only when a real contract changes. Patches need one CSV row.
COMPATIBLE_APIS = since('r91', POLICY)
COMPATIBLE_CONTROLLERS = since('r99a', RUNTIME)
MEMBER_NAME_APIS = since('r95', POLICY)
GUARDED_APIS = since('r181', POLICY)
LOCATION_CONTROLLERS = since('r256', RUNTIME)
DISK_APIS = since('r259', POLICY)
TEMPLATE_APIS = since('r269', POLICY)
GPU_OVERVIEW_APIS = since('r272', POLICY)
GPU_HISTORY_APIS = since('r274', POLICY)
ACCOUNT_TRAINING_APIS = since('r277', POLICY)
GROUP_CONTROLLERS = since('r279a', RUNTIME)
GROUP_APIS = since('r279', POLICY)
RESUME_CONTROLLERS = since('r284a', RUNTIME)
RESUME_APIS = since('r284', POLICY)


@dataclass(frozen=True)
class State:
    controller: Version
    api: Version
    enabled: bool = False
    enrollment: bool = False
    hardware: bool = False
    web: bool = False
    trial: bool = False

    @property
    def supports_students(self):
        return self.api in (early.STUDENT_API, early.GPU_API) or self.academic

    @property
    def academic(self):
        return self.api == early.ACADEMIC_API or self.members

    @property
    def members(self):
        return self.api in (early.MEMBER_API, early.MEMBER_V2_API) or self.services

    @property
    def services(self):
        return self.api == early.ACCOUNT_API or self.per_task_training

    @property
    def per_task_training(self):
        return self.api == early.R87_API or self.independent_requests

    @property
    def independent_requests(self):
        return self.api == early.R90_API or self.managed_gpu_access

    @property
    def managed_gpu_access(self):
        return self.api in COMPATIBLE_APIS

    @property
    def resource_templates(self):
        return self.api in TEMPLATE_APIS

    @property
    def gpu_overview(self):
        return self.api in GPU_OVERVIEW_APIS

    @property
    def group_controller(self):
        return self.controller in GROUP_CONTROLLERS

    @property
    def group_training(self):
        return self.api in GROUP_APIS

    @property
    def resume_controller(self):
        return self.controller in RESUME_CONTROLLERS

    @property
    def resume_training(self):
        return self.api in RESUME_APIS

    @property
    def resource_schema(self):
        if self.resume_training:
            return 50
        if self.group_training:
            return 49
        if self.account_training:
            return 48
        return 47 if self.gpu_history else 46

    @property
    def account_training(self):
        return self.api in ACCOUNT_TRAINING_APIS

    @property
    def gpu_history(self):
        return self.api in GPU_HISTORY_APIS

    @property
    def mounted_disks(self):
        return self.api in DISK_APIS

    @property
    def member_names(self):
        return self.api in MEMBER_NAME_APIS

    def binary(self, app):
        return {'lab-runtime': self.controller, 'lab-policy': self.api}[app]

    @property
    def manages_students(self):
        return self.controller in (early.STUDENT_CONTROLLER, early.STABLE_CONTROLLER) or self.daily_homes

    @property
    def home_locations(self):
        return self.controller in LOCATION_CONTROLLERS

    @property
    def daily_homes(self):
        return (
            self.controller
            in (
                early.DAILY_CONTROLLER,
                early.WORKSPACE_CONTROLLER,
                early.GPU_CONTROLLER,
                early.WEB_CONTROLLER,
            )
            or self.dav_burst
        )

    @property
    def dav_burst(self):
        return (
            self.controller in (early.DAV_CONTROLLER, early.HISTORY_CONTROLLER, early.PILOT_CONTROLLER)
            or self.personal_views
        )

    @property
    def personal_views(self):
        return (
            self.controller
            in (
                early.PERSONAL_INITIAL_CONTROLLER,
                early.PERSONAL_CONTROLLER,
                early.ACCOUNT_CONTROLLER,
            )
            or self.project_volumes
        )

    @property
    def project_volumes(self):
        return (
            self.controller in (early.R87_CONTROLLER, early.R88_CONTROLLER)
            or self.controller in COMPATIBLE_CONTROLLERS
        )
