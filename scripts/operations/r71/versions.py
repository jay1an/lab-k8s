"""Public release identities for verification, deployment and restoration.

Append backend builds to ../releases/backend.csv. Feature gates and graph
construction live in ../releases. Keep the existing operator imports stable.
"""

from releases.catalog import BY_NAME, STEPS, Version as Version
from releases.graph import (
    CURRENT as CURRENT,
    CURRENT_STEP as CURRENT_STEP,
    EDGES as EDGES,
    FORWARD as FORWARD,
    MAINTENANCE_PATHS as MAINTENANCE_PATHS,
    PATHS as PATHS,
    STATES as STATES,
    maintenance_path as maintenance_path,
    requires_empty_roster as requires_empty_roster,
    transition as transition,
)
from releases.initial import STATES as BOOTSTRAP
from releases.pins import (
    ACCOUNT_API as ACCOUNT_API,
    ACCOUNT_CONTROLLER as ACCOUNT_CONTROLLER,
    LEGACY_API as LEGACY_API,
    MEMBER_V2_API as MEMBER_V2_API,
    PERSONAL_CONTROLLER as PERSONAL_CONTROLLER,
    PILOT_CONTROLLER as PILOT_CONTROLLER,
    R87_CONTROLLER as R87_CONTROLLER,
    R87_SOURCE,
    R88_CONTROLLER as R88_CONTROLLER,
    STUDENT_API as STUDENT_API,
)
from releases.state import (
    ACCOUNT_TRAINING_APIS as ACCOUNT_TRAINING_APIS,
    GUARDED_APIS as GUARDED_APIS,
    State as State,
)

MAINTENANCE_RELEASES = STEPS

R71_TEMPLATES = {
    'lab-cpu-small': '6e1c61ce-11db-4d58-bd5d-5c578d6e75d5',
    'lab-gpu-t4': '7cc07e0c-789a-4d69-a3c3-c0df5b5cb3a7',
}
PREVIOUS_CATALOG = 'workspace-images-03e1bfc01dd6'
R71_CATALOG = 'workspace-images-e31e4d257a68'
R73_TEMPLATES = {
    'lab-cpu-small': 'aa0f6561-9ab4-4b77-833e-0ef3b5916d00',
    'lab-gpu-t4': '0e453bc9-9a85-4fd5-9dc1-f17fc11fd76b',
}
R73_CATALOG = 'workspace-images-10ccaacee2c5'
R79_TEMPLATES = {
    'lab-cpu-small': '0f93e79f-b9d1-455a-9f6e-aa674db73886',
    'lab-gpu-t4': '74e6c352-b3ba-4f45-8ea1-78ad86f27073',
}
R79_ARCHIVES = {
    'lab-cpu-small': 'b969bf5ee701b040350561151c68e6ad33acd502ece1a8ce6570bb6f06f372a3',
    'lab-gpu-t4': 'a7de9031fbbf60b9c3a28e7bfee98d0ae3ea1cd6c6e22ab921eee010e5dc9ad2',
}
R79_CATALOG = 'workspace-images-225acd3b3aed'
R87_OPERATOR = '1ad1378f9aa2dad0ae7d8f4cbb483172bc591f86'
R87_INVENTORY = '08d970dd0500e1c1105c29bbf16d0ea50b8438cc0fcc67ff8603dda8a23242c5'
R97_OPERATOR = '3e690ca1a6b98e1582c4a3f6e2ecb678202f5319'
R97_INVENTORY = '8c123a975a07880cb80c78eb8ef383c17a910ed07f0be9ccb6d2593d3b66e5aa'
STUDENT_OPERATOR = '30566b30b9de6678549b8cbc8058dd3b6aee5489'
STUDENT_INVENTORY = '8431333007bda475ff35cd7f2ac9a6d9621e774b2702d13d47d7b7c14f4a1b15'
TEMPLATES = R79_TEMPLATES
CATALOG = R79_CATALOG
CLOUD_EXCHANGE = '7e2af1908f490abdd9de52a22769c07cd7b3d78d'
CLOUD_PICKER_ORIGINAL = '1da2813e03c03cd0555ae26ee4d577e044aa556a'
CLOUD_PICKER = '6cba8e409d9608791187b47a9ef913be725374f1'
CLOUD_PAPER_UI = 'bb10a827977e808ea7fc9e31006a8b11e03fc3c0'
CLOUD_PAPER_LIB = '280825b5f016775c1a6fceb8c2a7eb29454381be'
CLOUD_PAPER_API = 'ff6d7d323ebf86f9b03021592511bda983f194e0'
CLOUD_MATERIALS = 'f3127a04ab1723440dcae8ab682467a0eb5394ba'
CLOUD_PAPERS = 'c30a37a2769ee1b35507926e0a6c49aeff08e86e'
# Unchanged Cloud applications retain the source of their last rollout.
R95_SOURCE = BY_NAME['r95'].version.source
PAPER_PREVIOUS = '8358e332a99ab6eaff979ab1af0c450f5a4b6f1a'
PAPER_CURRENT = '96312cf87975b717eb424655d11718c1f975ac75'
CLOUD_LINK = 'b66ff46df9ee9b22e0d67bbca1d50592f9c74988'
CLOUD_BASE = PAPER_CURRENT
CLOUD_TARGET = CLOUD_LINK
CLOUD_APPS = {'portal_link': CLOUD_LINK, 'lab_papers': PAPER_CURRENT, 'lab_exchange_dav': R87_SOURCE}
PORTAL_SERIES = 'r289'
PORTAL_REVISION = '44c6ab2443eb70a9259ca0087255ac14fa77f95f'
PORTAL_DIGEST = 'manifest:b267b3ea5e213d579438689135239ba2bb70991850188c697ba34b1d97f60da5'
PORTAL_PREVIOUS = 'portal-r286-bba6ad4cb055'

FLAG = 'LAB_POLICY_TRAINING_EXCHANGE'
HARDWARE = 'LAB_POLICY_TRAINING_HARDWARE'
MANAGED = 'LAB_RUNTIME_MANAGED_STUDENTS'
WEB = 'LAB_RUNTIME_WORKSPACE_WEB'
ENROLL = 'LAB_POLICY_STUDENT_ENROLLMENT'


# Named anchors still consumed by historical migrations and log verification.
R99_SOURCE = BY_NAME['r99'].version.source
R277_API = BY_NAME['r277'].version
R282_SOURCE = BY_NAME['r282'].version.source

# Releases through R97 used the hard-coded equivalent of the R99 T4 catalogue.
STATIC_PROFILES = frozenset(
    pin.source for state in BOOTSTRAP.values() for pin in (state.api, state.controller)
) | frozenset(BY_NAME[key].version.source for key in ('r91', 'r95', 'r97'))


def training_source(pin):
    return R99_SOURCE if pin.source in STATIC_PROFILES else pin.source
