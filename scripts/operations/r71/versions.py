"""Non-secret immutable release identifiers for verification and restoration."""
from dataclasses import dataclass, replace
import re

R71_TEMPLATES = {
    "lab-cpu-small": "6e1c61ce-11db-4d58-bd5d-5c578d6e75d5",
    "lab-gpu-t4": "7cc07e0c-789a-4d69-a3c3-c0df5b5cb3a7",
}
PREVIOUS_CATALOG = 'workspace-images-03e1bfc01dd6'
R71_CATALOG = 'workspace-images-e31e4d257a68'
R73_TEMPLATES = {
    "lab-cpu-small": "aa0f6561-9ab4-4b77-833e-0ef3b5916d00",
    "lab-gpu-t4": "0e453bc9-9a85-4fd5-9dc1-f17fc11fd76b",
}
R73_CATALOG = 'workspace-images-10ccaacee2c5'
R79_TEMPLATES = {
    "lab-cpu-small": "0f93e79f-b9d1-455a-9f6e-aa674db73886",
    "lab-gpu-t4": "74e6c352-b3ba-4f45-8ea1-78ad86f27073",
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
CLOUD_EXCHANGE = "7e2af1908f490abdd9de52a22769c07cd7b3d78d"
CLOUD_PICKER_ORIGINAL = '1da2813e03c03cd0555ae26ee4d577e044aa556a'
CLOUD_PICKER = '6cba8e409d9608791187b47a9ef913be725374f1'
CLOUD_PAPER_UI = 'bb10a827977e808ea7fc9e31006a8b11e03fc3c0'
CLOUD_PAPER_LIB = '280825b5f016775c1a6fceb8c2a7eb29454381be'
CLOUD_PAPER_API = 'ff6d7d323ebf86f9b03021592511bda983f194e0'
CLOUD_MATERIALS = 'f3127a04ab1723440dcae8ab682467a0eb5394ba'
CLOUD_PAPERS = 'c30a37a2769ee1b35507926e0a6c49aeff08e86e'
# Unchanged Cloud applications retain the source of their last rollout.
R87_SOURCE = 'a4c2235a647b668659f227e7770b1d5b63ec7341'
R95_SOURCE = '29959482088a2c062cc460307afe404ba7a2093a'
PAPER_PREVIOUS = '8358e332a99ab6eaff979ab1af0c450f5a4b6f1a'
PAPER_CURRENT = '96312cf87975b717eb424655d11718c1f975ac75'
CLOUD_LINK = 'b66ff46df9ee9b22e0d67bbca1d50592f9c74988'
CLOUD_BASE = PAPER_CURRENT
CLOUD_TARGET = CLOUD_LINK
CLOUD_APPS = {'portal_link': CLOUD_LINK, 'lab_papers': PAPER_CURRENT, 'lab_exchange_dav': R87_SOURCE}
R97_SOURCE = '14efe991fac19dd89059400479b5107680758ab4'
R99_SOURCE = 'fa6201d7347a7e9332fc992a9d1f7715264d62b3'
PORTAL_SERIES = 'r286'
PORTAL_REVISION = '936931298a662978c724e4e84c2a2a237caa744a'
PORTAL_DIGEST = 'manifest:bba6ad4cb055faf8d7a909283487a19df442c2a0cc41520a06a4cfe40d05697d'
PORTAL_PREVIOUS = 'portal-r284-91106ec6bd30'

FLAG = 'LAB_POLICY_TRAINING_EXCHANGE'
HARDWARE = 'LAB_POLICY_TRAINING_HARDWARE'
MANAGED = 'LAB_RUNTIME_MANAGED_STUDENTS'
WEB = 'LAB_RUNTIME_WORKSPACE_WEB'
ENROLL = 'LAB_POLICY_STUDENT_ENROLLMENT'
SOURCE = 'd95b8a010b30fcddc6b3c35946c60bb218d38d38'


@dataclass(frozen=True)
class Version:
    source: str
    digest: str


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
        return self.api in (STUDENT_API, GPU_API) or self.academic

    @property
    def academic(self):
        return self.api == ACADEMIC_API or self.members

    @property
    def members(self):
        return self.api in (MEMBER_API, MEMBER_V2_API) or self.services

    @property
    def services(self):
        return self.api == ACCOUNT_API or self.per_task_training

    @property
    def per_task_training(self):
        return self.api == R87_API or self.independent_requests

    @property
    def independent_requests(self):
        return self.api == R90_API or self.managed_gpu_access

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
        return self.managed_gpu_access and self.api != R91_API

    def binary(self, app):
        return {'lab-runtime': self.controller, 'lab-policy': self.api}[app]

    @property
    def manages_students(self):
        return self.controller in (STUDENT_CONTROLLER, STABLE_CONTROLLER) or self.daily_homes

    @property
    def home_locations(self):
        return self.controller in LOCATION_CONTROLLERS

    @property
    def daily_homes(self):
        return self.controller in (
            DAILY_CONTROLLER, WORKSPACE_CONTROLLER, GPU_CONTROLLER, WEB_CONTROLLER,
        ) or self.dav_burst

    @property
    def dav_burst(self):
        return self.controller in (DAV_CONTROLLER, HISTORY_CONTROLLER, PILOT_CONTROLLER) or self.personal_views

    @property
    def personal_views(self):
        return self.controller in (
            PERSONAL_INITIAL_CONTROLLER, PERSONAL_CONTROLLER, ACCOUNT_CONTROLLER,
        ) or self.project_volumes

    @property
    def project_volumes(self):
        return self.controller in (R87_CONTROLLER, R88_CONTROLLER) or self.controller in COMPATIBLE_CONTROLLERS


LEGACY_CONTROLLER = Version('f22fb88928c64323ab6ba279b5a98f96ddac7f8e',
                            '5d2d186f0c9e45a750b3428d34fb8bd510fa23b97580f11e6c564db0ef94e684')
LEGACY_API = Version('8f6ed23e9f183f8e4834152e2e583f4711ff7602',
                     'd77fc9a8b6adf5dfa6477f966b8bf5224ecb55c04443c4d7564395b751fba057')
CONTROLLER = Version(SOURCE, 'dace523283003d343fb615f927dfa7a8eac8e37fe707445b4f0195f77d02a325')
API = Version(SOURCE, 'a65a80e8f8ea674b8bd1805222a7d60bf8b0e8e121a2173cd2c4a5acb5ff23c2')
ENROLL_SOURCE = 'd058b4f54cebda5976c696ad418d7f237a5b8595'
STUDENT_CONTROLLER = Version(ENROLL_SOURCE, '2ff008f337523dc31c3a9486a93aafde0fca3bf51ceb5e4e7008ff6270cd86f8')
STUDENT_API = Version(ENROLL_SOURCE, '5208c2fc7a6916f68fe7f214c0208f3603fe7c6d1ab6d4ceeb1fd5d8011439d1')
STABLE_CONTROLLER = Version('4a80b8b31f4efd7f55c9f3fe8e4e93f415ffb259',
                            '26b526c9aeb1cd2c2210cabeb04c227e795fefcb24e9006397457619b7743f32')
DAILY_CONTROLLER = Version('99ae5ace63df41a5ca59616b70daa9e71dd3432d',
                           'e4b2559477a9559e49a175784895a744e7705dead94ea39028a4cd105ecc1f37')
WORKSPACE_CONTROLLER = Version('c4e643fbd77a6e8261b7993e19d10c0630ce6ed7',
                               'bb4911aa17a95b2adce94b5e97949f4643f594f61d969a8306e0f5b5e1ac544f')

GPU_SOURCE = '4f32e7e11de453b33f3556566a3d3d14b18a4089'
GPU_CONTROLLER = Version(GPU_SOURCE, 'f23019156fddc28ee6ff72103162c67307853f0216729fbe9b4f167634eab309')
GPU_API = Version(GPU_SOURCE, 'bbe44986db0472ffe3e7a36e810bd9e65d8fd121c3fa4f9bdcde470376a32ddd')

WEB_CONTROLLER = Version('745899f2af5942bbcdde769e3dbe6246287ac30e',
                         'fdfd47b1757c3c8639fb1e82e85431220de1ddb6fcb0a3caf5b50d2cc0f15e26')

DAV_CONTROLLER = Version('84e606fda7467351d5ae47acd27f05a6d15877d4',
                         '708a94e3b41e44128b85abf3e041827c89d132f74a3ede9551aec6abd2bed2da')

ACADEMIC_API = Version('813a1f397a4a07898da71a562da4f6b6fa3d8427',
                       'bdc8743be543800519c98da17ada9cf57f7c905b7d8b324b3d7823fca90007e0')

HISTORY_CONTROLLER = Version('478c68550817cc3d46e994a00f3d358ec4345489',
                             '3cef4c48e2a476a7fcc3069312299ca2eb4ae6849f41b5dad0897197783b2e53')

PILOT_CONTROLLER = Version('9032eb1ee3d51e58af1a17bcf41876dca37a5490',
                              'e38ba9e70dd732d54917456d568d19e56ce72d923436e7d2d63157ac6da48fc4')

PERSONAL_INITIAL_CONTROLLER = Version('677559673422e10c8618c3b98f608bf11421ddd5',
                                      '6f9522d58c6c469cb413a91be8162908dee225715e656298e5d452efc1ef75b2')

PERSONAL_CONTROLLER = Version('912becd1458c016ca17d1df2e8e0cfb97ee302d8',
                              'a0ea0e2da31670537f4f5203f4185e14efebd9298a9333d0b6a50431055761fd')

MEMBER_API = Version('a32f3bcfb5be6c858e3fa4e119f3e521aaba95e4',
                     '0eda38f53709d807c78ffaf749c26235dd0493074d34b2ff8b2303d8c28e8817')

MEMBER_V2_API = Version('b72fc19fc92fe02eed88d55178ba5542dd8eb133',
                        '22fb16d20e591639c5e525b0f0b3a1a403dda51d31571ddd960f89926e2313bd')

ACCOUNT_CONTROLLER = Version('8833538b84cf643461deadc16d6db22077a5ea72',
                             '673f88fdbd51b55d92cbd668a3e6e7cec1f78dfa8d9ce795892f2e64919ef927')
ACCOUNT_API = Version('8833538b84cf643461deadc16d6db22077a5ea72',
                      '4b83f3646e7e7bb3f2eff989a88bf115fb8b3ad91c3d2e809921278b47ac4599')

R87_CONTROLLER = Version(R87_SOURCE, '18d3b78473dc182672001e7966535364c69ae6ed8ca560b69bf833ee71de54a6')
R88_CONTROLLER = Version('ec199200981dd21415497e08c709d403ded9b278',
                         '8a7d5584a93a824000f94db24486cdfd9d29f0b1f46cb8650bf7d111936c5e26')
R87_API = Version(R87_SOURCE, 'db8fd862197fcb83741668b6d30baa7b57f3cf90d65c82c41597268b8cd7815d')

R90_API = Version('2ea483eaf1ce823452e70664e8d8bd985101a0c5',
                  'db4b87b68443010fbbe7fcd8e9153927f21f3543376f8c23ce5c93cbf4f93403')

# Post-R90 maintenance releases retain the R91 account and project APIs.
# Append one authenticated build per step. Changes to the database contract,
# activation flags or operator package require explicit compatibility checks.
R91_API = Version('def6bde705dc899872b8dd95a78960e4864892ea',
                  'f20eeea21edaf5f970711ee4ceb9cc2fcd345b983418f8ca3cb5e52118a054f7')
PRE_CATALOGUE_RELEASES = (
    ('r91', 'lab-policy', R91_API),
    ('r95', 'lab-policy', Version(R95_SOURCE, '796e381b002dd847ada189a1610f8585a89c82d6b7810f28f013c528c9b242b0')),
    ('r97', 'lab-policy', Version(R97_SOURCE, '94cfdbc18508d5a9b4442c5120f004a1b36db3f8ed7b0ed82a29d033882b1dc3')),
)
R106_CONTROLLER = Version('5f085af63967b998acab3921843bfab419dc4df1',
                          '0df1d6eda92f35d819e4bb7137c6ad02dfc106eaaa3cac30f19e71b2969fca12')
R108_API = Version('1c2bfaa9571f33cad754b4322b06df2982ca0c35',
                   'b381b75d7b9b1d5f2c21bafcae2e7b2455a8abecd9bd12834b1820589f35aa8b')
R109_API = Version('e9d5952ad76fb5a04373748356cc156f7ab84022',
                   '81f234495ad6b74153e200a6cde34e686d7bf36dba07b9a0f6d742d3bee83516')
R111_API = Version('5327843b9c01f7da712dc6701a23f7d7a68d0597',
                   'ed15f0c3124e9dbd83459e50b22a0d3be9a4c33556f342ada2ac171a1d208be8')
R115_API = Version('9708367abd6ce530a68f043307a0f96e78760eb7',
                   'c2d6e3b4cbebfeba020caf226bf1f1b1c414adb0781bf5cf31096f50ac2d3f5e')
R117_CONTROLLER = Version('55599ef191e79260e9d582d4520c147a51f9303e',
                          '5119325a8a0956b2248e0aaa1a030381cbaf0a03c8d67a7969e3047594a87614')
R119_API = Version('70bd9ba3e8bd10a473ee9a69fb52e5728f51e281',
                   'f7df0a307f80af632ba9510e9c8a299824934406306ca730012c36b2558591d1')
R121_CONTROLLER = Version('d31cd8a0d15b307f45387e18039ac0476f30f418',
                          'fe8dad8e6c69fa138c8369a4ba2fbd01b074ceb6590b668250bf6bcb7657e226')
R130_SOURCE = '8b15a64a5bda245802a01ae4b9aef8adea78bfc6'
R130_CONTROLLER = Version(R130_SOURCE, '5769f671bbf3d8229ac0d88628f3fa6b4c1c352e87e93fa4810b11bc125ca2f0')
R138_CONTROLLER = Version('e9466cb79aadb4a4ef9ec999c55628435cc286c0',
                          '75ffa372f32420bf36551ceefb05cf62cc1dfb038c051d35521c2b7db8d457c8')
R139_API = Version('96d22f9c629f46f2acecd99b34aea57322ddecb4',
                   '5a7dd72fc814a34aa643b074a9254f385772d223b74cdd4a01f207e3a31d6745')
R181_API = Version('7644a0f20502d5f7af16d34eff5c085bc5fd0be3',
                   'f1b4754237bafeb93c732ecd7538886e610f77ef4e8f4b0f3e99155c53f238dd')
R182_CONTROLLER = Version('835eb180d5eefd71d02311e33dabc0ffafcb99c3',
                          'dce60caa418e75d91fe9adf7aa1170360d1486caad025dafa4314ba1c2725b38')
R190_API = Version('2bb9e58b2f38cef2a8fcf47e19f1dcdd21c34129',
                   '9e21813fceeb33a44beb9d73ab3e4d4bf9f89f56131340a7e09f87ee7573dcfc')
R199_API = Version('97b165d1c555f0fa34321fd6efe09ac6959249a5',
                   '0a6619f4f2aa261b46f266a777df3fdf6cbe252d7256ce13207b56bc756b3c8a')
R207_API = Version('539a2f6502df4942b9f1587d46359f39d31f1045',
                   '0ac6d699fa644abca228bbea418a991a08cddffa463d8a4dffe022356759ea8d')
R223_API = Version('93cf92b5be5a3e7f3627b3a17aa161dc1899d264',
                   '4ad37e5f62efea0065540c639253e018206310bcfb410021142deef320780cca')
R229_API = Version('71b436c684b67d4acd3ea475949a387246a629b0',
                   'b7776fff5278e7b15f3465d46a687b6e9f6e6af7d4466e36b04ec4b8b48a1a82')
R234_API = Version('0bae844df4ae3719995ec96eba0ce96de06cc96d',
                   'e8a171c17f40f51744a2030af5b48eaab96f40c0040f83e3ae600a8a4e189a04')
R250_CONTROLLER = Version('7393df283c79a9f0dfddbe92c305c9b4fa57d947',
                          '3e8e7b39c0cb7cf0471ddeb6940c70b391927aa0250eff60f33f78dbae07635f')
R256_CONTROLLER = Version('06e08689bb2f727974a54c6f51633c4f0da076cd',
                          '2b3190462af02da042f7e728490886819d545f17d87d9659831727bd3f673091')
R258_CONTROLLER = Version('e5db5ce602c03a864f5cf96b944de0db455a451b',
                          '89ede5b92ab8fd9c1286f0672b1a2bdff505a6120eb4b9562259160497ef8f85')
R259_API = Version('e5db5ce602c03a864f5cf96b944de0db455a451b',
                   '54c7f746630e1d0e90251c2e258204bc6e6e71624346335430c021392a889390')
PRE_DISPATCH_GUARD = PRE_CATALOGUE_RELEASES + (
    ('r99a', 'lab-runtime', Version(R99_SOURCE, 'fa1ecb7649223f412f35b447409b3a8317ffb5c2ef81959840e65b7d9c9e7e3b')),
    ('r99', 'lab-policy', Version(R99_SOURCE, '42394635017efd5acce59aeab67e22ba670b60657a3b1eeb01368fc9ab92f09c')),
    ('r106', 'lab-runtime', R106_CONTROLLER),
    ('r108', 'lab-policy', R108_API),
    ('r109', 'lab-policy', R109_API),
    ('r111', 'lab-policy', R111_API),
    ('r115', 'lab-policy', R115_API),
    ('r117', 'lab-runtime', R117_CONTROLLER),
    ('r119', 'lab-policy', R119_API),
    ('r121', 'lab-runtime', R121_CONTROLLER),
    ('r130', 'lab-runtime', R130_CONTROLLER),
    ('r138', 'lab-runtime', R138_CONTROLLER),
    ('r139', 'lab-policy', R139_API),
)
# Add subsequent releases here so every new Runtime checks the replica grant.
R269_SOURCE = '218ef7e192f8afbcab5e3bf33bff2bdb8b56f342'
R269_API = Version(R269_SOURCE, '54b316df88ea857737d074b1c64e6c018d26b7d704119c8f71e9c26a630a3d15')
R270_CONTROLLER = Version(R269_SOURCE, '66e5efd5309ba8818cc36058db95f9ca8631ae3790907495099452d2462b9907')
R272_API = Version('3981ba6d45b04f6e2b87bcfcc0d98d50d8dd3c16',
                   'b3de436bc3751ea24629a0bccf2e2de5e7fcdf1686270d830bf36e67f893d928')
R274_API = Version('70e9712b57f200aaf086c8173a2dbdec89750001',
                   '20b62b3cfec899c0a1dea6037981c92ce4ff0fcef9961504c8570bcbaa5bb39c')
R277_SOURCE = '3f73c3ae21b13de81dcd7ac35a2546d58e4cb701'
R277_CONTROLLER = Version(R277_SOURCE, '7ea34a9e0b0f7ac16d0606b88c0d90ddfdee2e8b1909cc88c5fd6dd50f4de880')
R277_API = Version(R277_SOURCE, 'f158fafb7f5245d048e7ec555e48659d6287db7191c3f5598c42c0ca13ae8cea')
R279_SOURCE = '957daae6805e40f4c8b80fd8ccc1d8aa4c1c791d'
R279_CONTROLLER = Version(R279_SOURCE, 'd278c91899eee57f4caebe9e9f3861eccf50a4a7eedc44899b4b349e09c121b6')
R279_API = Version(R279_SOURCE, '3bf6c11fb8ec47921b581d58b05bf235cafa58825bf22a5d4b23d250e03db950')
R280_API = Version('a31d341ac24b4b17aa006f2a49fb3837a3c37780', '7d641e3e2d0effaf28bbd28863b178936260d863094078a1e2b38e8d4461fa05')
R282_SOURCE = 'a77bcbdc2c0016a2b8d16726384a8da7fd12e4a4'
R282_API = Version(R282_SOURCE, 'eb799246469a9241058ca4a13ca6a00b24b0472413b97b02b7afd47919066296')
R282_CONTROLLER = Version(R282_SOURCE, 'dca275743f6e91b7f43a4611dbe7cf11d7b48cfa3221cb64169e914595cc96b8')
R284_SOURCE = '79425aa85d08183f3d11fe004ec8abbd2de7fab6'
R284_CONTROLLER = Version(R284_SOURCE, '16ff9a26e0f0fad23670763dfb33a139002bc9dddeb324f5d1ca865bea8309e8')
R284_API = Version(R284_SOURCE, 'fb3545fcc8a52021ccc23be9de3367fc213fad35e8aaca699d46e594f7e4a35a')
R284B_CONTROLLER = Version('1ecb2e8f49b8527124a5c9d9b230c2310ab6226d',
                           'f0ed3525a09eb2ab5796a7d43aff8b7c34fdb60ff50f0beede490c72331834be')
R286_SOURCE = '936931298a662978c724e4e84c2a2a237caa744a'
R285_API = Version(R286_SOURCE, 'c8d6862fec4878aaf4282c99f03a754c3d51aba14aaf9cb2084c5022f24ba66e')
R286_CONTROLLER = Version(R286_SOURCE, '3a8dc08926d349fc59945572a95bb493f44e34c25a3a60d21ed48881c0d6824c')
R287_CONTROLLER = Version('a0279a102bc9a70292355f1e65a7b3f590eb48d9',
                          '3cdf60bce05a13345a5c2e59950cb58ce449da027c7f92caa1795a45da7f3824')
# Runtime accepts old jobs before Policy enables checkpoint requests.
RESUME_RELEASES = (
    ('r284a', 'lab-runtime', R284_CONTROLLER),
    ('r284', 'lab-policy', R284_API),
    ('r284b', 'lab-runtime', R284B_CONTROLLER),
    # Refuse incomplete selections at admission before tightening the runner.
    ('r285', 'lab-policy', R285_API),
    ('r286', 'lab-runtime', R286_CONTROLLER),
    ('r287', 'lab-runtime', R287_CONTROLLER),
)
RESUME_CONTROLLERS = frozenset(v for _, app, v in RESUME_RELEASES if app == 'lab-runtime')
RESUME_APIS = frozenset(v for _, app, v in RESUME_RELEASES if app == 'lab-policy')
GROUP_RELEASES = (
    ('r279a', 'lab-runtime', R279_CONTROLLER),
    ('r279', 'lab-policy', R279_API),
    ('r280', 'lab-policy', R280_API),
    # New optional peer evidence is accepted before Runtime ever sends it.
    # Drain training and reverse these steps on rollback.
    ('r282a', 'lab-policy', R282_API),
    ('r282', 'lab-runtime', R282_CONTROLLER),
) + RESUME_RELEASES
GROUP_CONTROLLERS = frozenset(v for _, app, v in GROUP_RELEASES if app == 'lab-runtime')
GROUP_APIS = frozenset(v for _, app, v in GROUP_RELEASES if app == 'lab-policy')
ACCOUNT_TRAINING_RELEASES = (
    ('r277a', 'lab-runtime', R277_CONTROLLER),
    ('r277', 'lab-policy', R277_API),
) + GROUP_RELEASES
ACCOUNT_TRAINING_APIS = frozenset(v for _, app, v in ACCOUNT_TRAINING_RELEASES if app == 'lab-policy')
GPU_HISTORY_RELEASES = (
    ('r274', 'lab-policy', R274_API),
) + ACCOUNT_TRAINING_RELEASES
GPU_HISTORY_APIS = frozenset(v for _, app, v in GPU_HISTORY_RELEASES if app == 'lab-policy')
GPU_OVERVIEW_RELEASES = (
    ('r272', 'lab-policy', R272_API),
) + GPU_HISTORY_RELEASES
GPU_OVERVIEW_APIS = frozenset(v for _, app, v in GPU_OVERVIEW_RELEASES if app == 'lab-policy')
# The API accepts both old and new observations. Upgrade it before the
# controller sends container times and roll the controller back first.
TEMPLATE_RELEASES = (
    ('r269', 'lab-policy', R269_API),
    ('r270', 'lab-runtime', R270_CONTROLLER),
) + GPU_OVERVIEW_RELEASES
TEMPLATE_APIS = frozenset(v for _, app, v in TEMPLATE_RELEASES if app == 'lab-policy')
DISK_RELEASES = (
    ('r259', 'lab-policy', R259_API),
) + TEMPLATE_RELEASES
DISK_APIS = frozenset(v for _, app, v in DISK_RELEASES if app == 'lab-policy')
LOCATION_RELEASES = (
    ('r256', 'lab-runtime', R256_CONTROLLER),
    ('r258', 'lab-runtime', R258_CONTROLLER),
) + DISK_RELEASES
LOCATION_CONTROLLERS = frozenset(v for _, app, v in LOCATION_RELEASES if app == 'lab-runtime')
# Only assemblies with a participating Policy can hold new phase starts
# during a Runtime upgrade. Install that capability on its own first.
GUARDED_RELEASES = (
    ('r181', 'lab-policy', R181_API),
    ('r182', 'lab-runtime', R182_CONTROLLER),
    ('r190', 'lab-policy', R190_API),
    ('r199', 'lab-policy', R199_API),
    ('r207', 'lab-policy', R207_API),
    ('r223', 'lab-policy', R223_API),
    ('r229', 'lab-policy', R229_API),
    ('r234', 'lab-policy', R234_API),
    ('r250', 'lab-runtime', R250_CONTROLLER),
) + LOCATION_RELEASES
MAINTENANCE_RELEASES = PRE_DISPATCH_GUARD + GUARDED_RELEASES
GUARDED_APIS = frozenset(v for _, app, v in GUARDED_RELEASES if app == 'lab-policy')
COMPATIBLE_APIS = frozenset(v for _, app, v in MAINTENANCE_RELEASES if app == 'lab-policy')
COMPATIBLE_CONTROLLERS = frozenset(v for _, app, v in MAINTENANCE_RELEASES if app == 'lab-runtime')


def maintenance_path(states, start, releases):
    """Extend a known state one binary at a time, each with its own web switch."""
    result = dict(states)
    previous = start
    paths = []
    fields = {'lab-policy': 'api', 'lab-runtime': 'controller'}
    for name, app, pin in releases:
        if app not in fields or not re.fullmatch('r[0-9]+[a-z]?', name) or name in result:
            raise ValueError('invalid maintenance step')
        if not re.fullmatch('[0-9a-f]{40}', pin.source) or not re.fullmatch('[0-9a-f]{64}', pin.digest):
            raise ValueError('use full Git revision and binary digest')
        current = result[previous]
        if not current.web or current.trial or current.binary(app).digest == pin.digest:
            raise ValueError('start from a full release and change one binary')
        if any(pin.digest == old.binary(app).digest for old in result.values()):
            raise ValueError('previous binary already has an explicit release contract')
        updated = replace(current, **{fields[app]: pin})
        disabled = name + '-web-off'
        if disabled in result:
            raise ValueError('duplicate web control')
        result[name] = updated
        result[disabled] = replace(updated, web=False)
        paths.append((previous, name, disabled))
        previous = name
    return result, tuple(paths), previous


# Adjacent states change exactly one service or admission flag. Pausing new
# enrollments keeps all already accepted accounts under active management.
STATES = {
    'initial': State(LEGACY_CONTROLLER, LEGACY_API),
    'runtime': State(CONTROLLER, LEGACY_API),
    'policy': State(CONTROLLER, API),
    'enabled': State(CONTROLLER, API, True),
    'student-runtime': State(STUDENT_CONTROLLER, API, True),
    'student-api': State(STUDENT_CONTROLLER, STUDENT_API, True),
    'enrolled': State(STUDENT_CONTROLLER, STUDENT_API, True, True),
    'stable': State(STABLE_CONTROLLER, STUDENT_API, True, True),
    'daily': State(DAILY_CONTROLLER, STUDENT_API, True, True),
    'workspace': State(WORKSPACE_CONTROLLER, STUDENT_API, True, True),
    'paused': State(WORKSPACE_CONTROLLER, STUDENT_API, True),
    'daily-paused': State(DAILY_CONTROLLER, STUDENT_API, True),
    'gpu-runtime': State(GPU_CONTROLLER, STUDENT_API, True, True),
    'gpu-api': State(GPU_CONTROLLER, GPU_API, True, True),
    'gpu': State(GPU_CONTROLLER, GPU_API, True, True, True),
    'gpu-paused': State(GPU_CONTROLLER, GPU_API, True, False, True),
    'web-off': State(WEB_CONTROLLER, GPU_API, True, True, True),
    'web': State(WEB_CONTROLLER, GPU_API, True, True, True, web=True),
    'dav': State(DAV_CONTROLLER, GPU_API, True, True, True, web=True),
    'dav-web-off': State(DAV_CONTROLLER, GPU_API, True, True, True),
    'academic-initial': State(DAV_CONTROLLER, ACADEMIC_API, True, True, True, web=True),
    'academic': State(HISTORY_CONTROLLER, ACADEMIC_API, True, True, True, web=True),
    'academic-web-off': State(HISTORY_CONTROLLER, ACADEMIC_API, True, True, True),
    'personal-pilot': State(PILOT_CONTROLLER, ACADEMIC_API, True, True, True, web=True),
    'personal-initial': State(PERSONAL_INITIAL_CONTROLLER, ACADEMIC_API, True, True, True, web=True),
    'personal': State(PERSONAL_CONTROLLER, ACADEMIC_API, True, True, True, web=True),
    'personal-web-off': State(PERSONAL_CONTROLLER, ACADEMIC_API, True, True, True),
    'members': State(PERSONAL_CONTROLLER, MEMBER_API, True, True, True, web=True),
    'members-web-off': State(PERSONAL_CONTROLLER, MEMBER_API, True, True, True),
    'members-v2': State(PERSONAL_CONTROLLER, MEMBER_V2_API, True, True, True, web=True),
    'members-v2-web-off': State(PERSONAL_CONTROLLER, MEMBER_V2_API, True, True, True),
    'account-runtime': State(ACCOUNT_CONTROLLER, MEMBER_V2_API, True, True, True, web=True),
    'account-pilot': State(ACCOUNT_CONTROLLER, ACCOUNT_API, True, True, True, web=True, trial=True),
    'accounts': State(ACCOUNT_CONTROLLER, ACCOUNT_API, True, True, True, web=True),
    'accounts-web-off': State(ACCOUNT_CONTROLLER, ACCOUNT_API, True, True, True),
    'r87-runtime': State(R87_CONTROLLER, ACCOUNT_API, True, True, True, web=True),
    'r87': State(R87_CONTROLLER, R87_API, True, True, True, web=True),
    'r87-web-off': State(R87_CONTROLLER, R87_API, True, True, True),
    'r88': State(R88_CONTROLLER, R87_API, True, True, True, web=True),
    'r88-web-off': State(R88_CONTROLLER, R87_API, True, True, True),
    'r90': State(R88_CONTROLLER, R90_API, True, True, True, web=True),
    'r90-web-off': State(R88_CONTROLLER, R90_API, True, True, True),
}
# Binaries through R97 declared the original T4 combination directly in Go.
# Its signed-off JSON equivalent lives in the first catalogue release.
STATIC_PROFILES = frozenset(
    pin.source for state in STATES.values() for pin in (state.api, state.controller)
) | frozenset(pin.source for _, _, pin in PRE_CATALOGUE_RELEASES)


def training_source(pin):
    return R99_SOURCE if pin.source in STATIC_PROFILES else pin.source


STATES, MAINTENANCE_PATHS, CURRENT_STEP = maintenance_path(STATES, 'r90', MAINTENANCE_RELEASES)
CURRENT = STATES[CURRENT_STEP]

# Pausing enrollment is independent of upgrading training. Explicit paths
# avoid accidentally allowing a downgrade when new states are added.
PATHS = (
    ('initial', 'runtime', 'policy', 'enabled', 'student-runtime', 'student-api',
     'enrolled', 'stable', 'daily', 'workspace', 'gpu-runtime', 'gpu-api', 'gpu'),
    ('daily', 'daily-paused', 'paused', 'workspace'),
    ('gpu', 'gpu-paused'),
    ('gpu', 'web-off', 'web', 'dav', 'dav-web-off'),
    ('dav', 'academic-initial', 'academic', 'academic-web-off'),
    ('academic', 'personal', 'personal-web-off'),
    ('personal-pilot', 'personal-initial', 'personal'),
    ('personal', 'members', 'members-web-off'),
    ('members', 'members-v2', 'members-v2-web-off', 'members-web-off'),
    ('members-v2', 'account-runtime', 'account-pilot', 'accounts', 'accounts-web-off'),
    ('accounts', 'r87-runtime', 'r87', 'r87-web-off'),
    ('r87', 'r88', 'r88-web-off'),
    ('r88', 'r90', 'r90-web-off'),
    *MAINTENANCE_PATHS,
)
FORWARD = {pair for path in PATHS for pair in zip(path, path[1:])}
EDGES = {frozenset(pair) for pair in FORWARD}


def transition(before, after):
    """Only one verified binary or admission switch can change at a time."""
    if frozenset((before, after)) not in EDGES:
        raise ValueError('select the adjacent release step')
    left, right = STATES[before], STATES[after]
    return 'lab-runtime' if left.controller != right.controller or left.web != right.web else 'lab-policy'


def requires_empty_roster(left, right):
    # The previous controllers do not own all of the new PVC selections.
    return ((left.supports_students and not right.supports_students)
            or (left.daily_homes and not right.daily_homes))
