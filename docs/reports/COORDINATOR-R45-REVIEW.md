# R45 入口与角色复审

## 第三次复审

**本次只转发下列四项，W5 等待合流后的固定版本。** W1 与 W2 可并行，最终挂载依赖 W2 交付实际组 ID。W3 和 W4 各自独立，不需要等待资料库。

- [W1 网关与外部存储](#w1-网关与外部存储)
- [W2 登录与撤权](#w2-登录与撤权)
- [W3 个人盘备份、W4 首次创建](../coordination/workers/R45-STUDENT-READINESS.md)，按小节分别转发。W4 继续暂停正式资料库接线。

2026-12-12（新加坡时间），中央 `617f99d`。W1 已交 `ebb3682`，W2 已交 `b283b4e`。**两份修订均需继续完善，当前不合流为验收版，不开放资料库。** 现场仅做只读检查。本轮登录、授权和写入试验均限定在本机回环和临时目录。证据目录 `/home/jay1an/coder/development/target/review-r45.Q8MXYK2w/qa/`。

### 网关

- 现场从控制节点直查 `.205` DNS，cloud 的 A 记录为 `192.168.1.205`。系统解析路径未得到 A 记录。直连 HTTP 8080 的 `/status.php` 显示 Nextcloud 34.0.6 已安装、维护关闭。指向 `.205:443` 并携带 cloud SNI 时握手失败。门户、IdP discovery、校验用 apps 主机仍是 200 / 200 / 400，证书验证通过。现行证书到期 2027-03-09 15:06 SGT，SAN 仍只有原三项。
- W1 的三个单测通过。独立合成配置用准确监听地址及本地测试 CA。新增一条 cloud 路由与一组证书路径后完全保留其余 JSON，Caddy 2.11.9 校验通过。改用回环监听与测试后端，原三类主机返回各自标记，cloud 请求保留 Host 并转发 HTTPS 协议。回环代理源地址不能作现场 `trusted_proxies` 的依据。
- `scripts/review/r45/gateway.py` 的正例通过，四个反例均错误地退出 0 并写入候选。当前脚本使用子串 `.205:443` 选择服务，`192.168.2.205:443`、`192.168.1.205:4430` 都被接受。cloud 与 coder 共用 SAN 的证书及不受信任的自签证书也被接受。Caddy 配置可加载无法证明客户端信任或选中了正确服务。见 `w1-acceptance.log`、`loopback-proxy.log`。
- 现场 systemd 的用户和组都是 `lab-portal-gateway`，README 末段要求将新私钥装成 root 0600，该服务账号不能按普通文件权限读取。另有旧版公开私网 A、四 SAN、已删除的 `--cert-sans` 和旧 OCC 参数示例。请只保留可执行的一套说明。

### 成员使用路径

- 三节点 Ready，两个工作区 Pod 运行，四块 Longhorn 个人盘和四个只读公共声明均 Bound。两个备份目标可用。`nas-main` 最近一次 Completed 在 12 月 2 日 20:45 SGT。四块个人盘中两块没有 `lastBackupAt`，PVC 未见定时任务选择标签，卷均只有 default 组，StorageClass 没有对应的 selector，集群当时没有 Longhorn RecurringJob。没有据此推断用户是否选择自动备份。
- 回环 Runtime 的 daily 用例在中央和 W3 `003be01` 都创建了任务，但没有把已绑定的个人盘关联到该任务。对照 [Longhorn 1.13 选卷规则](https://longhorn.io/docs/1.13.0/snapshots-and-backups/scheduling-backups-and-snapshots/)，补测重点为本人卷、其他成员卷、停用以及重复同步。详见 `home.json`、`home-target.log`、`home-worker.log`。
- 线上门户元数据为 `86bddf1`，当前 JS 未含试用指南或公共资料入口。中央指南和资源卡片五项通过，新域名生产构建通过。另跑首次使用场景，在中央与 W4 `30dd72a` 的总览、申请页均复现个人盘未配置时「创建工作区」仍跳转至 `/templates`，就绪对照两处正常。这个测试只涉及前端引导，不证明服务端允许启动。见 `portal-build.log`、`portal-target.log`、`portal-worker.log`。
- [分别转发 W3 与 W4 的任务](../coordination/workers/R45-STUDENT-READINESS.md)。这两项可独立合流。W4 本轮只处理首次使用，保留资料库开关关闭和原有设计。

### 登录、目录和撤权实测

统筹在回环地址独立安装 Nextcloud 34.0.6.2、user_oidc 8.13.0、files_external 1.26.0、PHP 8.3、SQLite，使用 Keycloak 26.8.2 的独立 realm、12 个合成账号和临时 CA。走实际 HTTPS 授权码、PKCE S256、网页登录表单、Cookie 会话、应用密码和 WebDAV。这里使用 HTTP 客户端，未运行图形浏览器。外部存储为本机临时目录，未接 NAS 或现网 Coder。

**先验证原配置。** 将 W2 的 client、mapper、群组移入独立 realm，替换测试地址和本地生成的凭据。12 个账号的签名、issuer、subject、client 与群组路径均符合预期。关闭该客户端 Full Scope Allowed 后 12 项也通过。5 份 JSON 可解析。安装时 `user_oidc:provider nextcloud --show` 返回 1，`--output=json` 读到本次 provider ID 为 1。先使回调与安装生成的精确路径一致，再用 W2 原白名单登录。

| 项目 | 实际结果 |
| --- | --- |
| 路由 | 本机默认生成 `/index.php/apps/user_oidc/login/1` 与 `/index.php/apps/user_oidc/code`。启用重写后生成不含 `/index.php` 的路径，按该路径登记后教师也可登录。不能把数字 1 或重写方式写死到现网。现场 HTTP 的 `/login` 与 `/index.php/login` 均返回 200，尚未证明 OIDC 回调。 |
| W2 原表达式 | 插件补充分隔符后内部斜杠提前终止正则，PHP 报 `Unknown modifier '('`。学生与教师的实际回调均为 403，查询个人身份均为 401。 |
| 仅修正白名单的对照 | 11 个组过滤样例通过。12 个登录中 7 个具备师生资格的账号回调 303、身份 200。仅资料组、仅站点组、仅平台组、空组、同名异路径五组回调 403、身份 401。 |
| 本地账号 | 本地 admin 从直接登录入口完成登录并验证 admin 组。与本地账号同名同邮箱的 OIDC 账号仍能登录，出现 Database 和 user_oidc 两个不同 UID，未合并。需要开通前的冲突检查。 |
| 实际 GID | `unique-uid=1` 时师生组 GID 为当前 provider 派生的哈希。W2 的 JSON 对照表不会自行生成短名组。把学生换成仅教师再登录，旧学生组仍在，切回后仍有两个组。须处理残留关系。 |

对照环境使用的 OCC 选项如下。

```sh
--group-whitelist-regex='/^\/(?:lab-students|lab-teachers)$/D'
```

核对 [8.13.0 命令参数](https://github.com/nextcloud/user_oidc/blob/v8.13.0/lib/Command/UpsertProvider.php)、[群组导入与移除](https://github.com/nextcloud/user_oidc/blob/v8.13.0/lib/Service/ProvisioningService.php)和 [ID 派生](https://github.com/nextcloud/user_oidc/blob/v8.13.0/lib/Service/LocalIdService.php)。证据见 `install.log`、`kc-groups.log`、`scope.log`、`original.log`、`control.log`、`rewrite.log`、`legacy.json`、`separate.json`、`group-switch.log`。初次本地 admin 请求未通过，改用实际生成的登录地址、同源请求头和登录跳转后验证成功，见 `emergency.log`。

**临时目录与权限。** W1 的 `--backend-config` 经 OCC 拒绝。实测使用 `files_external:create <目录名> local null::null --config datadir=… --applicable-group=…`，挂载创建时限定组，随后在隔离环境用 `files_external:option <id> readonly true` 配置公共入口。两个目录各有单独管理入口，关闭分享。现场要先从挂载层将公共入口设为只读，避免创建与设置选项之间出现写入窗口。

| 身份及动作 | 观测 |
| --- | --- |
| 学生、教师、学生兼平台组、学生兼异路径资料组 | DAV 列表 207，两个公共目录均能读 200，写 403，管理路径写 404。未列出备份、归档或 Home。平台组访问 Nextcloud 用户管理 API 为 403。 |
| 学生兼资料委派 | 在 Nextcloud 显式授予本地资料组，原公共入口仍只读。两个管理入口均可写入，学生从公共入口读回相同内容。测试个人空间的 5 MiB、100 MiB PUT / GET / DELETE 均为 201 / 200 / 204，逐字节相同。 |
| 教师兼站点资格 | 资格本身没有站点管理权。显式加入及移出 Nextcloud admin，用户管理 API 依次 403 → 200 → 403。 |
| 仅在 Keycloak 撤销资料或站点委派 | 确认新签发的群组已移除。旧会话、重新登录及已有应用密码仍可写管理目录或访问管理 API。显式移除对应 Nextcloud 本地组后，会话与应用密码分别失去对应能力，写入 404、管理 403。 |
| 移除全部师生资格 | 新登录 403，旧会话和原应用密码读文件仍为 200。隔离试验禁用该 NC 用户后，身份接口 401、DAV 503。清除该测试用户原有登录凭据后两者均为 401。重新启用不会恢复旧会话，无资格仍拒绝。恢复资格后可重新登录并取得相同 UID。 |

证据见 `mount-map.json`、`role.log`、`grant.log`、`dav-size.log`、`revoke.log` 和 `deactivate.log`。以上为统筹对照环境，未把本地修正计作 W2 产品交付。没有给真实用户授权或撤权。临时服务、数据库、会话、密钥与试验文件已清理。

### 隔离环境复用

W1、W2 在各自目录下生成独立副本，命令会拒绝覆盖已存在的目录。已验证只解出干净程序和私有 PHP 运行配置。自行在副本安装隔离 SQLite，端口仅绑定回环。Keycloak 和 JDK 原始缓存位于中央 `target/review-round6-joint/auth5-inputs/unpacked/`，各复制到自己的临时目录中运行。

```sh
qa=/home/jay1an/coder/development/target/review-r45.Q8MXYK2w
trial=$(mktemp -d)
bash "$qa/prep.sh" "$trial/instance"
cd "$trial/instance"
./php -v
```

### W1 网关与外部存储

沿用 `/home/jay1an/coder/worktrees/w1-platform-storage` 的 `ebb3682`，读中央 `/home/jay1an/coder/development/docs/reports/COORDINATOR-R45-REVIEW.md` 第三次复审。已有完整渲染和基本证书检查通过，保留。可与 W2、W3、W4 并行。复现命令如下。

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage/deploy/platform/nextcloud
central=/home/jay1an/coder/development
python3 -m unittest test_cloud_gateway -v
CADDY="$HOME/.cache/coder-notebooks-edge.DnHrznwN/caddy" python3 "$central/scripts/review/r45/gateway.py" ./cloud-gateway-plan.py
```

1. 仅选实际 `192.168.1.205:443` 上的目标服务，核对旧站点在该服务，拒绝其他地址、端口和歧义。证书仅含 cloud，证明链、主机名、有效期与配对，拒绝覆盖旧域、私自签发及手填 SAN。隔离正例仅在测试子进程信任生成的 CA，现场使用系统信任。独立测试中 1 项通过，4 项失败。失败不写新文件，输出不得覆盖输入配置或证书。测试用临时目录自动清理。
2. 统一 README。删去要求在公共 DNS 发布私网 A 记录、合用四域证书及调用旧参数的说明。沿用独立 DNS-01 与校内/VPN 解析。对照中央 `scripts/operations/lab-domain-stage1.py` 和 `lab-domain-stage2.py`，提供只读预检与回退，校验实际服务账号可读、目录权限、证书续期后的分阶段验证、代理地址和直连 HTTP 保持。现网操作交统筹。
3. 在隔离目录纠正外部存储示例，按安装版 OCC 的 help 验实际命令。创建时已经限定可用组，避免默认对所有人可见。普通浏览与资料维护使用不同入口，只连两个批准目录。W2 交真实组 ID 后再固定映射，不能直接将组显示名用作 GID。附文件读回、权限拒绝、索引刷新及删除试验文件的证据。现场 NAS 与真实深链单列待验。

只用自有临时目录、合成证书与隔离账号，不读现网私钥，不改网关、DNS、集群或 NAS。交独立提交、复现输出和更新后的 `docs/reports/W1-R45.md`。不要重做 R44 或重新下载依赖。

### W2 登录与撤权

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 的 `b283b4e`，读中央 `/home/jay1an/coder/development/docs/reports/COORDINATOR-R45-REVIEW.md` 第三次复审。隔离 Keycloak 的完整路径 mapper 已通过 12 个账号对照，请保留。实测关闭该客户端 Full Scope Allowed 后同样通过，请在最小权限配置中明确此项。以下命令在原配置复现师生组均被过滤，在转义后的对照上通过 11 项。

```sh
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
central=/home/jay1an/coder/development
qa=$central/target/review-r45.Q8MXYK2w
"$qa/php" "$central/scripts/review/r45/groups.php" "$qa/lib/user_oidc" deploy/coder-candidate/r45/nextcloud-user-oidc.env
"$qa/php" "$central/scripts/review/r45/groups.php" "$qa/lib/user_oidc" "$qa/repaired-example.env"
```

1. 按 8.13.0 实际语法修正路径分隔符和 OCC 参数，保留 `sub` 和唯一 UID。用 `occ user_oidc:provider nextcloud --output=json` 及安装后生成的链接核实 ID、issuer 和回调。登录资格只允许完整路径的师生组。以当前 provider 的真实 GID 对应 W1 存储，不能依赖显示名或硬编码隔离实例的哈希。收拢 README、配置、旧角色表与报告，只留一套操作规则。
2. 用隔离实例交可执行、可重复的开户冲突检查与委派授予/撤销步骤。已存在同名或同邮箱账号须在放行前明确处理，不能把没有合并当成已经拦截重复账号。身份用 issuer、sub 与实际 provider 对应。资料权限、站点 admin 权限、Lab Policy 权限各自独立，不能只给资格组却没有应用内操作。测试撤销资料组、撤销站点管理和失去全部师生资格，分别记录原会话、重新登录、已发 WebDAV 应用密码及其显式撤销。检验角色切换后旧映射，保留本地应急 admin。门户暂不展示资料管理员标记。
3. 首先把隔离的可用组 ID 获取办法及挂载条件给统筹供 W1 使用，无需等现网证书。复用本机缓存，单独建临时目录和回环服务，避免读取现网配置与凭据。交独立提交、命令、脱敏结果和更新后的 `docs/reports/W2-R45.md`。不写真实 Keycloak、Nextcloud、Coder、NAS 或集群，不在参数、报告或 Git 放密码及 token。

### 合流与现场

统筹按提交逐项复测。W3 和 W4 的新增修订各自验收，分开合流。资料库先验公信 HTTPS、直连 HTTP、代理识别和旧入口，再验实际 OIDC、账号冲突、应用内赋权与撤权，最后只接批准的两个 NAS 目录。需要现场签发、root 操作或生产写入时走联合窗口。W4 在实际链接确认后再接线，当前无资料角色投影。固定版本后 W5 用受控账号验证真实浏览器、WebDAV 和 Coder 工作区读取同一份资料。

## 历史复审

以下是已经被第三次复审替代的旧提示词，保留用于追溯。

2026-12-12。核对 W1 `38797ad`、W2 `44176ee` 的提交和报告。两份候选可继续准备，当前暂缓 W4 正式接线和 W5 验收。

| 核验项 | 结果 |
| --- | --- |
| Nextcloud 后端 | `192.168.1.205:8080/status.php` 返回 200，版本 34.0.6，维护关闭 |
| DNS | 向 `.205` 查询 `cloud.lab.apple1ab.site` 返回 `.205` |
| HTTPS | 直连 `.205` 并指定 cloud SNI，TLS 握手报 alert 80，请求没有进入 HTTP。Coder 门户和现有 IdP discovery 仍返回 200 |
| W1 测试 | 3 项通过，覆盖合成网关的新增路由、拒绝错误证书输入、保留已有 Host |
| W2 测试 | 4 份配置 JSON 解析通过，Nextcloud 侧 provider、群组同步、角色映射、撤权和账号关联尚无实际证据 |

## 请转发给 W1

从 `38797ad` 续做。现场 DNS 已能解析，HTTP 后端健康，cloud 域名 TLS 握手仍失败。准备增量 Caddy 候选和可回退操作单，优先增加仅覆盖 cloud 的独立公信证书。用真实公开证书 SAN 和实际网关布局做验证。查清 Nextcloud 看到的代理源地址，验证直连 HTTP 和经代理 HTTPS 的兼容性。全局 URL 覆盖需限定为代理来源，或由实测反向代理识别替代。不要建议把私网地址写入公共权威 DNS，以现有校内 DNS 和 VPN split DNS 为范围。交精确 HTTPS 入口及页面/WebDAV 路径，记录旧入口与 Coder、IdP、应用通配域的对照结果。需 root 或改动现网的步骤交统筹。更新 `docs/reports/W1-R45.md`。

## 请转发给 W2

从 `44176ee` 续做。交付 Nextcloud 34.0.6 兼容的 `user_oidc` 具体版本、provider 和登录门控配置，并在隔离实例跑登录、群组和权限的正反例。使用不可变 issuer/subject 关联账号，既有账号按明确规则核对后再绑定。角色按完整群组路径或不可变 ID 做精确匹配。把普通访问资格与资料管理员、Nextcloud 站点管理员、Lab Policy 管理员委派拆开，验证仅有委派组而无师生资格时的行为。明确 `lab-users` 的生成或真实可用组名、站点管理员如何得到实际 Nextcloud 权限、撤权对浏览器和 WebDAV 的生效边界。向 W4 交门户可读取的受信字段及脱敏响应；若暂无门户角色投影，明确由 Nextcloud 显示资料角色。维持本地应急 `admin` 入口。更新 `docs/reports/W2-R45.md`。

W1 与 W2 可并行。W2 的本地隔离验证无需等现场 HTTPS，W2 的现场验证依赖 W1 入口。正式接线和 W5 固定版均待复核。

## 第二次复审（2026-12-12）

| 交付 | 独立复测 | 判定 |
| --- | --- | --- |
| W1 `03f7d93` | 4 项单测通过。独立命令探针以普通文本作为证书和私钥并手填 SAN，退出 0、报告 `certificate_added: true`，但 `--output` 仅包含摘要，不能作为 Caddy 候选配置。现场 DNS `.205`、Nextcloud HTTP 200，指定 cloud SNI 的 HTTPS 仍为 TLS alert 80。Coder、IdP、应用通配域为 200/200/400，证书验证通过。 | 渲染、实际证书和现场代理转发待验。 |
| W2 `db1e955` | 5 份 JSON 均可解析。上游 8.13.0 声明兼容 Nextcloud 29–36、PHP ≥8.2，示例中主要 OCC 参数存在。实际 mapper 仍为 `full.path=false`；白名单允许只有委派组的账号登录。上游登录路由用数字 provider ID，`/login/nextcloud` 不能作已验证入口。无安装、真实登录、WebDAV 或撤权矩阵。 | 角色字段和入口待修，站点管理员实际授权仍需联验。 |
| W4 `1fec303`（报告 `30dd72a`） | 独立复跑 3 项 R45 用例及 TypeScript 检查通过。默认关闭，普通成员与 Coder 入口正常，未推断资料管理员；无实际 Nextcloud 登录或目录证据。 | 前端底稿可保留，正式入口继续关闭。 |

不设置 R45 固定验收版，不发 W5。转发下面两个补项，W1/W2 可以并行；W4 暂不用再派。

### 转发 W1 · 可实际安装与验证的 HTTPS 候选

沿用 `w1-platform-storage`，从 `03f7d93` 继续。请把 `cloud-gateway-plan.py` 的输出拆为可供 `caddy validate` 使用的完整候选与脱敏摘要；输入已有网关配置时只加入 cloud 路由和独立证书。含不存在、非 PEM、SAN 不含 cloud、过期、证书私钥不匹配的负例；不要把手填 SAN 当作证书证据。更新 README，统一使用仅覆盖 cloud 的公信证书及校内/VPN split DNS，保留 coder、IdP、apps 现有证书、入口和路由。给出一个可以执行的现场步骤，明确 DNS-01、续期、准确代理来源、保留直连 HTTP、`caddy validate` 和回退。用隔离目录说明外部存储如何对同一 NAS `datasets/models` 提供师生只读、资料管理员可写，备份/归档/个人盘不挂载。实际证书签发、root 读写和网关切换交统筹，不读取或提交私钥。交提交号、复现命令、隔离证据和仍须现场验证的项。

### 转发 W2 · 固定角色门控并跑实际登录矩阵

沿用 `w2-round6-auth-evidence`，从 `db1e955` 继续。统一配置和报告，使用完整 Keycloak 群组路径或稳定 ID 做精确授权，去掉仅依赖末级组名的判断。学生/教师是登录资格；资料维护、Nextcloud 站点管理和 Lab Policy 管理分别加在原账号上。只有委派组但没有师生身份时应拒绝普通 SSO，独立本地 `admin` 仅应急。按你固定的 Nextcloud/user_oidc 版本从实际生成链接取得数字 provider ID 和准确 callback，不用 `/login/nextcloud` 占位。隔离实例测学生/教师只读、本人账号加资料委派可写、平台管理员无 Nextcloud 管理权、站点管理员的独立授予与撤销、同名本地账号不静默合并、委派组同名异路径不匹配，以及浏览器/WebDAV 的撤权行为。交角色契约、脱敏证据、命令和提交号；若无安全的门户角色投影，明确不显示资料管理员标记。可以用隔离 HTTPS 先做，现网验证等 W1。

W1 公信 HTTPS 和 W2 角色矩阵齐备后，统筹用实测链接和角色契约核对 W4，不使用占位链接。合流并固定 ref 后再给 W5 做联验。
