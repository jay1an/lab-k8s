# A1：候选身份、官方 Coder 与中文门户接入

状态更新：**用户已批准且 A1 服务器部署验收通过；Mac 浏览器等待证书/域名配置后联合验收。** 实际配置、现场修正和恢复入口以 [已执行记录](executed/A1/README.md) 为准，服务器17/17、真实HTTPS协议19/19通过。不要重放下面的历史初始化步骤；A0/三个库/两个测试账号均已存在。时间按新加坡时间记录。四 worker 暂停，统筹只修改站点操作配置与验收工具，没有修改产品 Go/React 或重做制品。下方保留原准备计划，涉及“待确认/未执行”的历史描述以本条和执行记录覆盖。

本地执行包：`/home/jay1an/coder/development/target/prepare-a1-68d115ec`。入口为本目录 `prepared/A1/` 的统筹操作工具；本地包内保存同一份代码、固定 W2 身份初始化 helper、清单和私有输入。工具默认只检查或 dry-run，不会自行部署。

## 1. 用户已确认及待确认范围

已确认并完成：A0 独立持久 PostgreSQL、三个数据库与独立角色、运行包卷、初始备份。用户已执行网关只读检查，并明确选择**独立候选 CA**。签发在本地完成；旧 CA 和旧网关均未修改，候选 CA 签发私钥不进入部署包或集群。

**待本次确认**：导入四个已验收镜像到控制节点；创建下面的新资源、初始化两个新测试身份及维护 owner；在三个现有候选库中分别由服务执行正常 schema 迁移、记录身份和零额度；给网关追加候选域名/证书和路由；服务器 hosts 添加两个候选域名。网关 unit 不支持 reload，切换需要一次短暂 restart，失败自动恢复原链接和 hosts。此确认不包括任何 Home/NFS/配额操作、工作区、GPU、Runtime/准入部署或旧账号迁移。

## 2. 入口与证书

| 项目 | 本次值 |
| --- | --- |
| 门户 | `https://coder-candidate.lab.internal/lab/` |
| 身份服务 | `https://idp-candidate.lab.internal/realms/lab-candidate` |
| 官方回调 | `https://coder-candidate.lab.internal/api/v2/users/oidc/callback` |
| 完整退出回跳 | `https://coder-candidate.lab.internal/lab/signed-out` |
| CA | `Lab Candidate Root CA 2026`，365 天 |
| 公开 CA 文件 | 执行包 `candidate-ca.crt` |
| 公开 CA SHA256 | `dd4df564360249a7f559251bfda1a5e34333631bb12f5489d4834f9f0d9c14a0` |
| 叶证书 | 180 天，覆盖 coder、idp 及 `*.apps.coder-candidate.lab.internal` |

电脑访问前需信任这份新 CA，并将两个候选主机名解析到 `10.0.0.179`。服务器端 hosts 和 Coder Pod 的 hostAliases 仅解决服务器/Pod 解析，不能替代用户电脑设置。hosts 不支持应用通配域名；应用域名 DNS、PTY/IDE、Jupyter/VS Code 均留到后续工作区阶段。不要忽略浏览器证书警告或关闭服务端 TLS 校验。

签发私钥保留在 `/home/jay1an/coder/candidate-authority/lab-candidate-20261117/ca.key`（0700 目录/0600 文件），不复制到网关/Pod。只把叶证书及其私钥装入本次网关 release。Coder 配置公开 CA bundle，包含官方镜像原有系统根和本候选根，不覆盖掉公共 CA，也不配置假的 HTTPS 别名。

## 3. 具体资源与范围

执行包 `OBJECTS.json` 列出完整对象名。29 个唯一非 Secret 对象、9 个静态 Secret；真实 Coder 初始化后才产生 2 个动态 Secret，共 **40 个新对象**。Coder bootstrap 和最终 Deployment 是同一对象的两个有序版本，不能一起批量 apply。

新 Namespace 只有 `lab-idp-candidate`、`lab-policy`、`lab-portal-candidate`、`lab-resources`；沿用 A0 的 `lab-coder-official`。不创建或更新旧 Namespace 中的对象。

| 服务 | 地址 | 外部入口 |
| --- | --- | --- |
| 官方 Coder v2.38.7 | `172.21.250.20:3000` | coder 域名的其它路径 |
| 中文生产 Portal | `172.21.250.21:8080` | `/lab`、`/lab/*` |
| Policy public | `172.21.250.22:8099` | 精确 `/api/v2/lab/platform` 前缀 |
| 优化 Keycloak 26.8.2 | `172.21.250.23:8080` | idp 域名的候选 realm 登录/退出/资源白名单 |
| Resources | `172.21.250.24:18710` | 仅 Policy 内部读取 |
| Policy internal | 动态 ClusterIP，8100 | 不配置网关路由 |
| Keycloak management | 同内部 Service，9000 | 不配置网关路由 |

五个静态地址已在真实 ServiceCIDR 中核对且未占用；执行前再次核对，冲突即停。不使用新 NodePort、registry 或防火墙端口。所有基础服务首轮为 1 副本，固定 `lab-control-01` 并带控制节点 toleration，不改变 taint；这是单节点试点，不宣称高可用。

Resources 的 ClusterRole/Role 只有 get/list 节点、Pod、metrics 和新命名空间的遥测 ConfigMap；没有写权限。不会恢复旧遥测 DaemonSet。节点容量和分配来自真实 Kubernetes；没有新遥测时逐卡型号、显存、利用率等字段只能如实显示未知/缺失，A1 不承诺逐卡遥测齐备。Resources Service 使用 18710，与 Policy 配置一致；API egress 同时覆盖实际 ServiceIP:443 和控制节点 endpoint:6443，CNI 实效留现场验收。

### 使用的镜像

官方 Coder 直接使用控制节点已有的 `ghcr.io/coder/coder@sha256:16d20b8bdda73cda5eb5f00d3992dc1a18f797f41422099761a798756dfdcc74`。

本次仅从已验收本地 OCI 归档导入：

| 镜像 | manifest digest |
| --- | --- |
| `localhost/lab-policy` | `sha256:68be16d93a77581381688fcd3101be1547eb8c4ed18c180c041b13dee42a5822` |
| `localhost/lab-resources` | `sha256:bb1ba2df88ccf390a69ef621fa702a1792ee25f0129fe546ed7135c5b54e0e43` |
| `localhost/lab-portal` | `sha256:22d71613f14b9af9080c173bdec9eed8be260432b5eaeb33b33ec4269ef57eb5` |
| `localhost/lab-keycloak` | `sha256:111d57b9d6704a9e70678213ca1d39da99ff3e5f1d856eb3fe982e91171d2f0c` |

导入指定 `--local --platform linux/amd64 --digests --base-name`，逐项确认精确 manifest 别名，不能把 config digest 当镜像摘要。Keycloak 使用已验证的构建期优化版本，`start --optimized`、UID1000/GID0、只读根、PostgreSQL 持久化；不用 R7 的 start-dev/H2。Runtime 镜像本阶段不导入、不启动。

## 4. 网关追加行为与旧入口保留

固定原 release `/opt/lab-portal/releases/coder-web-bae4ce749ec9cd7a`，配置 SHA256 `6516d3e7be020c340cb627fc2860f8fe2bd2fc2dfe88c0c316ca742988500566`。任何漂移即停，不覆盖现场新改动。

新 release 为 `/opt/lab-portal/releases/lab-candidate-a1-68d115ec`。旧文件通过指向原不可变 release 的 symlink 保留，不读取/复制旧私钥；旧三条 route、末尾 403、证书列表和 default SNI 保留。新 route 插在末尾 403 前，继承现有 LAN 来源范围；只追加候选叶证书。

- `/lab/` 静态页面 → Portal；精确 Lab API 前缀 → Policy 8099；其它 Coder 路径 → Coder。
- `/internal` 及下级路径拒绝；IdP 管理、master realm、health/metrics 不公开。
- 公网侧 `POST /api/v2/users/first`、`POST /api/v2/users/login` 固定 403。GET 的 first-user 存在性探测保留，OIDC 初始化/回调和注销保留。这使维护 owner 的临时密码 bootstrap 只能经过私有回环 tunnel。
- Cookie/CSRF/Set-Cookie 原样透传，不注入服务 token。Caddy 维护 HTTPS forwarded 协议。

主机工具 `host_step.py` 默认只读；只有确认执行后才使用 `--execute`。它先校验固定输入、四归档、证书链/域名/公私钥和原配置，导入镜像，再 staged validate、原子换链、restart、真实 CA 校验的 403 探测；失败恢复旧链接和 hosts。运行时是否能穿过 CNI 到后端仍需下一步实测，不能从静态规则存在推出网络已通。

## 5. 联合执行顺序

以下步骤是统筹在获准后执行的清单，不让 worker 执行，也不把本文件作为自动授权。

1. 重新执行包内 `tools/preflight.py --bundle <包>`；保存新 baseline、核对 A0 Ready/绑定、旧 11 控制器仍停、服务地址和新对象名无冲突，验 `SHA256SUMS`。
2. 用户在服务器终端执行包内 `tools/host_step.py --bundle <包> --execute`。sudo 只在终端输入密码。此步骤导入四镜像、两行域名映射和候选 HTTPS 追加切换；不运行 kubectl 写。
3. 统筹 create `manifests/00-namespaces.yaml` 和 `private/static-secrets.yaml`；create `manifests/10-idp.yaml`。等待实际 deployment Ready，检查只读根、UID、真实 DB 连通；失败即停。
4. 运行 `tools/bootstrap_step.py --bundle <包> --step realm --execute`。只通过自己启动的回环 tunnel 调官方 Admin API，创建全新 realm 并回读长度 5、简体中文、禁止注册和归属 marker。解决 Coder 启动前需要 issuer discovery 的依赖。
5. 由新 CA 验证公开 issuer discovery 的 issuer/端点精确值。create `20-coder-base.yaml`、`21-coder-bootstrap-private.yaml`，等待实际 Coder Ready；核对运行包只读挂载原 A0 PVC。
6. 运行 `tools/bootstrap_step.py --bundle <包> --step users --execute`。官方 first-user API 私下创建强密码维护 owner；固定 W2 helper 创建两个五位密码 IdP 账号、对应官方 `login_type=oidc` Coder member。核对三个真实 UUID 互异、普通用户没有 owner。签发 scopes 精确为 `[workspace:read,template:read,user:read]` 的 **24 小时** token，校验 `/users/me` 为维护 owner。产生动态 Secret、UUID 证据和零额度 SQL；没有用 SQL 修改 Coder 身份。
7. **立即**只对 Coder apply `22-coder-oidc-only.yaml`，等待新 Pod Ready。公开 `/api/v2/users/authmethods` 必须 password=false、github=false、oidc=true。失败不发布凭据；保留临时管理路径封锁。
8. create 实际 `private/dynamic-secrets.yaml`、`30-policy.yaml`，等待 Policy migrations 完成；启动 Resources 与 Portal 清单。通过现有 A0 PG 的私有 psql 输入 `zero-budgets.sql`，只为这两个新 UUID 置零 CPU/RAM/GPU/workspaces/Home/Scratch 并保持 NOT_CONFIGURED Home；不生成 UID、PV、Grant 或 binding。计算池显示尚未开放。此步骤在把登录信息交付用户前完成。
9. 核对 Coder/Lab 的匿名 401、两身份真实 OIDC 后同 UUID、成员无管理权/管理员有、页面中文、资源真实来源、CSRF、刷新与双浏览器隔离、退出后 IdP/Coder 都离开且重新进入需认证。真实 TLS 验证不得跳过。保存脱敏证据，给三个候选库追加一次 schema/账号后的持久备份。
10. 核对旧 PV/PVC UID/spec/Bound、旧控制器、A0 PG、三个节点；只在全部通过后交付实际门户地址和本地私有账号文件位置。回填实际非 Secret 清单到 `executed/A1/`，记录现场状态与未通过项。

24 小时 RO token 用于本次联合验收；到期前需按受控维护流程续签/轮换 Secret。不能把本次短期 token 宣称为无需维护的长期生产配置。bootstrap 有 started checkpoint，半途中断后不能盲目重跑创建步骤；先核对本次真实账号与 marker，不删除账号/库来“重新来过”。

## 6. 验收记录与回滚

已通过：公开证书链/三个主机名/公私钥匹配；本机真实 Caddy HTTPS/路由与静态清单检查 **36/36**；现场只读预检 **9/9**。详见执行包 `evidence/{candidate-pki,profile-validation,preflight}.json`。本机网关使用真实 Caddy、新证书和本机 mock 上游，**没有改现有网关，不证明集群 CNI、真实 issuer 或浏览器信任已通过**。

待现场：真实镜像导入、A1 Pod/迁移/账号、CNI、公开 issuer TLS/回调、简体中文登录/退出、资源 API、用户电脑的 CA 信任和解析。Home、CPU/GPU、PTY/IDE 均不是本阶段通过项。

回滚保持数据：

1. 使用包内 host tool 的 `--rollback` 先撤候选路由并恢复原 symlink/hosts；保留原配置与旧证书。正常回滚不依赖候选镜像或叶私钥仍在。
2. 按明确的 5 个新 Deployment 名缩容至 0；不使用 namespace 批量删除。不自动恢复旧平台 11 个已退役控制器。
3. 保留 A0 PG/三个库/账号记录、3 PV/PVC、运行包、Secret、已导入镜像和初始/新增备份；不执行 DROP、PVC/PV 删除、NFS 清理或按前缀扫删。
4. 如需撤销新用户凭据，明确指定本轮两个 UUID，通过官方停用/撤 token 流程操作并保留记录；IdP 停用不能冒充 Coder 会话已经撤销。未发生用户数据迁移。

Root CA 签发私钥还需另行离线备份；当前没有声称已做离线 CA 备份。候选服务恢复/生产高可用/长期身份运维在后续形成正式运行手册。
