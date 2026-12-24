# 项目、训练结果和实验文件的 WebDAV 服务

现网说明见 [R76 接入与回退](../../../../scripts/operations/r76/README.md)。每位已开通的学生沿用自己的服务。工作区与网盘从同一块个人盘读取项目和任务结果，实验盘仍是单独的卷。

- [目录映射和过滤](internal/exchange/home.go)限定可见路径。项目的[上传与更新](internal/exchange/home_upload.go)在原目录暂存，完整性检查通过后才发布。
- Nextcloud 的[挂载提供程序](nextcloud/apps/lab_exchange_dav/lib/Mount/PersonalProvider.php)依赖原有的单人授权。更换或撤回授权后，不沿用旧挂载编号。
- 发布程序和控制器共同使用[固定清单](../../../../services/lab-runtime/internal/davrelease/release.json)。原始镜像、程序摘要和发布来源分别核对。

## R50 试点记录

下面是原版试点的接口和离线验证步骤。正式环境使用上方 R76 手册。

这是 R50 个人实验文件试点的 W4 候选，**默认关闭**。它只新增本目录；没有论文、门户、
工作区模板、NAS、Nextcloud 生产实例或线上配置改动。服务每人一个单副本 Pod，在本人
`coder-u-<coder_uuid>` 命名空间挂载本人的 `exchange-<storage_id>` PVC 到 `/data`，
只提供 HTTPS WebDAV。Nextcloud 只挂一个名为“我的实验文件”的 external storage。
除原来的双人合成测试入口外，R50-12 增加了显式、默认关闭的单账号 `render-single`/
`verify-single` 入口，以及只允许精确服务范围的 Nextcloud 应用
`nextcloud/apps/lab_exchange_dav`。

## 目录与接口

- `cmd/exchange-dav/`：静态 Go HTTPS WebDAV 二进制，使用本地缓存的
  `golang.org/x/net/webdav`，不手写 DAV 协议。
- `internal/exchange/`：严格 Basic 凭据、generation 撤销、挂载门、文件系统限制、
  临时文件原子发布和 HTTPS 服务。
- `tools/exchange_ctl.py`：绑定/卷几何校验、默认关闭的 plan/credential 生成、
  PVC/PV/Pod 观察核验、轮换、撤销和快照回滚。
- `tools/nextcloud_external.py`：一次性临时 Nextcloud 的 `files_external` apply/
  verify/refresh/remove/adopt；不记录明文凭据。
- `tools/mount_binding.py`：创建成功时保存的受控 mount 绑定记录（mount ID、用户、
  backend、host/root、计划/身份代次、可信 plan/卷记录和单账号 artifact 摘要）；
  deletion authorization 只使用该绑定，不用挂载名猜对象。
- `tools/exchange_revoke.py`：单账号交换区撤权与 DAV 清退编排器；不导入或调用中央
  现场脚本，通过可注入的发布、确认、挂载和 DAV 清退适配器执行重试与回读。
- `nextcloud/apps/lab_exchange_dav/`：R50-12 的最小 Files External 后端应用，
  默认关闭、不修改 Nextcloud 核心。它把“单个账号 + 精确服务名/8443/根路径”的
  本地地址访问限定在受控挂载内；未安装或未添加 scope 时完全不生效。
- `test-local.sh`：依赖检查、Go 测试、构建、隔离协议与临时 Nextcloud 联调。
- `tests/fixtures.json`：从共享的两人合成夹具复制；不改中央。
- `examples/options.{active,disabled}.json` 与 `examples/fixture-nc-1/`：接口和候选
  manifest 样例（样例没有凭据文件，必须由受控发布器生成）。
- `examples/options.production.json`、`examples/single-record.json`、
  `examples/single-expected.json`：单账号入口的生产摘要/ready 记录样例；只有
  `options.production.json` 使用固定的生产镜像摘要，没有测试标记。

### 固定 URL 与路径

绑定 `storage_id`、`coder_uuid`、`nc_uid`、`posix_uid`、`enabled`、`generation`
来自 W2。服务 URL 固定为：

```
https://exchange-dav-<storage_id>.<namespace>.svc:8443/<nc_uid>/<storage_id>/
```

`<namespace>` 固定为 `coder-u-<coder_uuid>`。Nextcloud plan 的 `host` 是
`https://exchange-dav-…:8443/<nc_uid>`，`root` 是 `/<storage_id>`；`service.dav_url`
与 `nextcloud.host/root` 都在 `verify` 中逐字节检查。不可传 `/`、别的用户根或多级
根。`host` 含 scheme，对应 R49 plan 的 `webdav` 风格；实际 Nextcloud backend 使用
`dav`，plan 同时记录 `nextcloud_backend: dav`。单账号入口使用下文默认关闭的
`nextcloud_backend: lab-exchange-dav`，不改变双人兼容入口。

### Nextcloud 生产接线（试点默认关闭）

- **证书 SAN**：DAV 证书必须使用内网 CA 签发，并精确包含当前服务名
  `exchange-dav-<storage_id>.<namespace>.svc` 的 DNS SAN。不能只给 IP、短名、
  通配符或其它用户的服务名；`plan.nextcloud.host` 固定使用 `https://` 和这个服务名，
  `root` 固定为 `/<storage_id>`，Nextcloud 必须保持 `secure=true`、
  `tls_verify=true`。证书或 CA 变更后，先验证新 SAN 和信任链再切换。
- **仅内网 CA 信任**：Nextcloud 的信任配置必须包含该内网 CA；不要把 `verify` 改为
  false，不要以“先连通”为由加入宽泛或临时不受控 CA。若 Nextcloud 的公共信任
  bundle 不能与 DAV 的内网信任隔离，应先建立单独的内部 CA bundle/受控配置并评审，
  不得让 DAV 验证退化为不校验证书。
- **代理例外**：只有生产 Nextcloud 已配置 HTTP 代理时，才在 `proxyexclude` 中追加
  精确的 `exchange-dav-<storage_id>.<namespace>.svc`（保留已有条目）；不得写
  `*`、整个 `.svc`、集群 CIDR 或关闭代理校验。没有代理时不要为绕过问题新增代理或
  例外。代理例外不绕过下一条本地地址策略。
- **本地地址策略**：Nextcloud 生产基线保持 `allow_local_remote_servers=false`。
  `.svc` 解析到私有地址，Files External 的 DAV `fopen`/上传路径经过 Nextcloud 的
  HTTP 客户端，会在没有例外时拒绝本地目标。**禁止**为了试点全局设置
  `allow_local_remote_servers=true`、`verify=false` 或在所有请求上打开
  `allow_local_address`；现有 OIDC 的条件例外也不能扩大到 DAV。生产启用前必须完成
  一个经评审的**窄范围例外**：只对当前用户固定的 DAV 服务名、只对 Files External
  的 DAV 请求传递 `allow_local_address`（或采用不经过客户端本地地址限制的等价受控
  设计），并验证其它外部地址仍被拒绝。Nextcloud 34 核心没有 per-mount/per-host
  本地地址开关；R50-12 的最小受控实现是下文的 `lab-exchange-dav` 应用，它默认关闭、
  只注册一个 Files External 后端、只对精确 allowlist 打开必要请求，不改核心。
  在该应用未安装、未启用、scope 为空或 scope 不匹配时，R50 仍保持关闭。
- **密钥轮换与撤销**：TLS 密钥/证书轮换时，用同一内网 CA 重签包含精确 SAN 的新证书，
  更新 TLS Secret 并滚动 DAV，确认 Nextcloud 只信任内网 CA；CA 轮换必须先安装新
  内网 CA、验证新链，再移除旧 CA，不能关闭 TLS 校验。DAV Basic 凭据轮换使用
  `exchange_ctl rotate` 推进 generation，再以受控 OCC 更新该用户 Nextcloud mount 的
  凭据并回读验证，旧 generation 立即 401；撤销使用 `revoke`，移除 Nextcloud
  mount、停止/删除 DAV Deployment/Service/NetworkPolicy，保留 PVC、`files` 数据和
  备份。不要记录或放入模板、日志、计划文件、工作区的明文凭据。

测试夹具为了回环 Nextcloud 临时设置 `allow_local_remote_servers=true`、临时 CA 和
本地端口；这些设置只存在于隔离测试，不能复制到生产配置。

### 单账号定点接入（R50-12，默认关闭）

**先核实的 NC34 调用路径**：`OC\Files\Storage\DAV::init()` 用
`Sabre\DAV\Client` 直接 cURL，供 `stat`/列目录/`mkdir`/`delete`/`move` 使用；
这条 Sabre 路径没有 Nextcloud 的本地地址检查。`fopen()` 的 GET 和 `uploadFile()`
的 PUT 则走 `IClientService`，由 `Client::preventLocalAddress()` 在全局
`allow_local_remote_servers=false` 且没有 per-request
`nextcloud.allow_local_address=true` 时拒绝本地目标。核心 DAV 后端没有 per-mount/
per-host 本地地址开关；隔离测试用原生 `dav` 挂载到回环时，读文件直接得到
`Host "127.0.0.1" violates local access rules`。这里没有可用的原生窄范围开关，
所以交付最小的 Files External 应用，而不是全局放开。

**显式入口**（只有显式命令才进入；默认 `render` 仍要求双人 fixture）：

```bash
cd deploy/coder-candidate/r50/cloud
python3 -IB tools/exchange_ctl.py render-single \
  --record examples/single-record.json \
  --expected-binding examples/single-expected.json \
  --options examples/options.production.json \
  --out /path/to/private/single-state
python3 -IB tools/exchange_ctl.py verify-single \
  --state /path/to/private/single-state \
  --record examples/single-record.json \
  --expected-binding examples/single-expected.json
```

- `render-single` 只接受一份 ready 记录（单个对象或长度为 1 的 fixture 列表），以及
  一份独立的 expected binding/namespace/exchange。记录/期望必须同时给出完整身份和
  `pvc_uid`/`volume_handle` 可信卷锚点；空、多条、已撤销、disabled、测试选项、
  `image_test_only=true`、`test_nextcloud_base_url`、非固定生产摘要、身份/namespace/
  卷/generation 漂移全部拒绝。不会创建第二个用户，也不会在 plan 中预写未来的
  pending/revoked 状态；`single-account.json` 只描述当前 active 单账号试点。
- 单账号生产镜像固定为基础项目中的
  `lab.local/lab-exchange-dav@sha256:5224fcd3e2c496df7c6b013942bef7f88811903644d3baac0649e53380685bed`。
  只改摘要中的测试 `b…`、浮动 tag 或 `image_test_only` 都会拒绝。
- `single-account.json` 输出 expected 身份/卷、生产 image、backend、host/root，以及
  `verify_single`、`nextcloud_apply`、`nextcloud_verify`、`nextcloud_remove`、
  `revoke`、scope allow/revoke 和 app enable 指令。它不写 password；auth 与
  `nextcloud-credential.json` 仍只在 mode-0700 状态目录，凭据文件为 mode-0600。
- 单账号/双账号的 `apply` 只有在 OCC 创建并回读到唯一真实 mount 后才写
  `nextcloud-mount.json`（mode-0600）：包含受控 mount ID、用户、真实 storage 类型、
  host/root、plan generation、binding generation、可信 plan 身份/卷记录以及
  `single-account.json` 摘要。`nextcloud_external.py remove` 必须读到并核对这份绑定；
  记录缺失、计划代次不符、host/root/backend/用户/组/auth/HTTPS 变化、同名同目标新 ID、
  重复或新授权均拒绝 delete 和 scope revoke，并提示先核对/采用绑定。相同授权已
  清理后的重放不写 OCC 对象。
- 升级前已存在、但没有 `nextcloud-mount.json` 的旧 mount 不会被按名称猜测删除；核对
  实际 ID 后使用 `nextcloud_external.py ... adopt --state <state> --mount-id <id>` 写入
  同等绑定（只读回写绑定，不 delete/revoke），再执行 remove。没有绑定的旧单账号状态
  会 fail closed；双人旧计划的 `exchange_revoke` 读取路径仍兼容缺省 `dav`，旧 journal
  缺少 backend 字段时按当前 plan 补全后校验，但新代码不会再允许按旧名称删除新 mount。
- 原有双人 `render`/`verify`/`rotate`/`revoke`/`rollback` 保留；单账号 plan 的
  `rotate` 保留 targeted backend，`revoke` 仍可生成禁用代次并由原有撤权接口使用。

**Nextcloud 应用与默认关闭**：

- 安装仅复制本目录 `nextcloud/apps/lab_exchange_dav` 到 Nextcloud 的 `apps/` 目录，
  并显式执行 `occ app:enable lab_exchange_dav`；`files_external` 必须已启用。
  不修改 Nextcloud 核心，不新增路由，不改变 OIDC，不触碰其它应用。
- 应用默认没有 allowlist（`lab_exchange_dav:list` 为 `[]`），后端 identifier 为
  `lab-exchange-dav`，仅 Files External 管理员可见。scope 接口：

```bash
occ lab_exchange_dav:allow --user=nc-1 \
  --host-url=https://exchange-dav-<sid>.coder-u-<uuid>.svc:8443/nc-1 \
  --root=/<sid>
occ lab_exchange_dav:list
occ lab_exchange_dav:revoke --user=nc-1 \
  --host-url=https://exchange-dav-<sid>.coder-u-<uuid>.svc:8443/nc-1 \
  --root=/<sid>
```

- scope 精确限定：Nextcloud/DAV 用户相同、服务名严格匹配
  `exchange-dav-<32hex>.coder-u-<uuid>.svc`、端口固定 8443、host path 恰为
  `/<nc_uid>`、root 恰为 `/<storage_id>`；每个用户最多一个 scope，重复或不同 scope
  报错。后端在存储构造时再次核对 owner、DAV 用户名、host、root；TLS 必须
  `secure=true` 且 `verify=true`，不匹配即失败，不会回退到全局本地例外或原始 `dav`。
- 存储的 Sabre 客户端禁用重定向，只把精确服务名加入 `CURLOPT_NOPROXY`；Nextcloud
  HTTP 客户端包装只对精确 HTTPS host:8443 + 根路径的请求添加
  `nextcloud.allow_local_address=true`，禁用重定向、固定使用实例证书 bundle 并保留
  主机名验证；其它 URL 直接抛错。PSR `sendRequest()` 在该包装上 fail closed，不提供
  绕过入口。代理环境下只排除这个精确服务名，保留其它代理配置。
- 删除 Files External mount 时，应用监听 `StorageDeletedEvent`，**仅当没有剩余对该
  用户生效的 scoped mount**（同用户、global 或组）时才撤销对应 scope；
  `lab_exchange_dav:revoke` 仍是显式可撤回接口。`nextcloud_external.py apply` 对
  `nextcloud_backend=lab-exchange-dav` 的 plan 先调用 allow、再创建 mount，创建失败
  只在没有其它同用户 mount 占用 scope 时撤销 scope；`remove` 只按可信 mount 绑定
  删除精确 ID，删除后在没有其它同用户 mount 时再次 revoke（幂等）。应用或命令
  不存在、scope 不匹配、创建/回读失败都会使 apply 失败，不会退回核心 `dav`。双人
  plan 的 `nextcloud_backend=dav` 路径保持不变；`nextcloud_external.py verify` 对
  单账号 plan 还核对绑定、可信 artifact 和精确 scope 存在（revoked 时为空）。
- 隔离测试需要让精确 `.svc` 服务名在无集群 DNS 的临时 Nextcloud 中落到回环。测试
  专用包装设置 `W4_EXCHANGE_TEST_RESOLVE=<精确host>:8443:127.0.0.1`，应用只接受
  与当前 scope 的 host/port 完全一致且目标为 127.0.0.1 的值，并把它作为 cURL
  `CURLOPT_RESOLVE` 提供给 Sabre 和 Nextcloud 客户端。生产环境不得设置这个变量；
  它不是部署接口，也不放宽 scope。除该隔离解析映射外，测试使用真实 Nextcloud
  34、真实 Files External 应用、真实 TLS/DAV 与临时 CA，不使用 mock 代替 Nextcloud。

**失败与回退**：安装但未 enable、enable 但 scope 为空、用户/服务/根不匹配、证书
不受信任、代理错误、重定向或非目标地址均失败；不自动修改 `allow_local_remote_servers`
或 `verify`。回退顺序为：删除该用户 mount（自动或显式 revoke scope）→ 验证
`lab_exchange_dav:list` 为空 → 需要时 `occ app:disable lab_exchange_dav` 并移除应用
目录 → 保留全局 `allow_local_remote_servers=false`。删除 DAV Deployment/Service 与
PVC 由原有清退流程负责，本应用不删除任何卷或 Nextcloud 用户数据。

### 严格开关与默认关闭

`enabled`、`tls_verify`、`enable_sharing`、`readonly` 必须是 JSON 布尔值，字符串
`"true"`、整数和省略语义不会被当成 true。`enabled` 默认 false；只有显式 true 才生成
auth、Nextcloud 凭据和 manifest。`tls_verify` 必须 true、`enable_sharing` 必须 false、
`readonly` 必须 false，否则在有 `enabled` 时拒绝。`filesystem_check_changes` 必须是
整数 1（也接受 0/2，但本候选默认/样例为 1）。`cloud_pod_labels` 是必填的
“已核对”标签集合，样例取中央只读脚本中的 `app: nextcloud`；发布前必须用
`verify --cloud-pod-json` 或统筹现场 Pod 标签复核，不能把它当成已验证的集群事实。
启用时必须包含 `app: nextcloud`，生成/核验的 cloud 与 DAV ingress selector 都使用
该精确标签集合；不接受仅按 Namespace 或空 selector 放行。

`examples/options.active.json` 使用明确的**合成测试摘要**
`lab.local/lab-exchange-dav@sha256:bbbb…`（64 个小写 `b`）并设置
`"image_test_only": true`；生成样例中的 `lab.example/image-test-only: "true"`
注解同样标明仅供测试。受控发布器必须改用实际非特权镜像的 64 位摘要，否则
`image_test_only` 必须为 false；占位符、浮动标签、非受控仓库、缺失/大写摘要均被拒绝。
样例 manifest 不得直接 apply。

Enabled manifest 的 Deployment Pod 模板必须显式设置
`nodeSelector: {lab.example/role: compute}`，不用 `nodeName`，也不接受其他节点选择器。

## 服务安全边界

- Deployment 的交换卷挂载固定为 `/data` 且 `subPath=files`；不得挂卷根。服务要求
  `/data` 是 `/proc/self/mountinfo` 中的**精确挂载点**且只能有一条记录。Longhorn
  NFSv4 实测有两种等价子目录表示，必须逐字节完整匹配：
  - 内核 `root` 为 `/` 时，NFSv4 来源路径必须恰为 `/<volumeHandle>/files`；
  - 内核 `root` 为 `/files` 时，NFSv4 来源路径必须恰为 `/<volumeHandle>`。

  来源先拆分为 `host:/path`，server 非空、path 绝对；与期望路径做完整相等比较，不使用
  `strings.Contains`。因此卷根 `root=/` + `host:/<handle>`、重复 `files`、前后缀碰撞、
  `..`/`.`/重复斜杠、尾斜杠、多一级、错卷、错目录均被拒绝；多 mountinfo 记录无法
  唯一确认也拒绝。`--expected-fstype=nfs4`、`--expected-source=<本人 volumeHandle>` 和
  `--expected-uid=<posix_uid>` 在 manifest 中必填；服务拒绝本地文件系统替代、缺失
  挂载、卷根、错误属主和非 0700 权限。`files` 目录必须由绑定 UID 所有、权限恰为
  0700。启动还做写入探测；挂载/目录/写入/TLS 校验任一失败即退出，不监听端口。
- 服务拒绝以 root 启动；`--expected-uid` 与进程 EUID、数据目录属主一致。清理遍历
  不跳过 `lost+found` 或其他目录：卷根挂载会在清理前被拒绝，若 `files` 内存在
  不可读目录则启动失败而不是放宽遍历。Longhorn RWX NFSv4 的 `files` 由 W1 初始化。
- 只能通过每个 Pod 自己的 auth 文件获得 Basic 凭据；auth 文件只存每次 generation
  的 SHA-256，明文凭据只在控制端模式 0600 的 `nextcloud-credential.json`，随后交给
  Nextcloud OCC。凭据不进入日志、用户工作区、plan、manifest 或业务模板。
- 每个请求重新读取 auth 文件；generation 变化立即拒绝。上传流每读一块都检查，撤销
  时 in-flight 上传以错误结束且不发布最终文件。`/healthz` 在 auth disabled 时返回
  503，便于撤销核验；Deployment 的 readiness/liveness 使用独立的 `/readyz` 与
  `/livez`（`/readyz` 接受合法 disabled auth），这样撤权期间 Pod 不会被就绪探针
  摘除或被 liveness 重启。编排器仍检查所有期望副本的旧凭据都被拒绝，不能只凭
  Pod Ready 或 health 通过就卸载。
- 文件系统逐级 `Lstat`：拒绝路径 `..`、绝对/反斜杠/空段、保留临时名、任何符号链接
  （包括跨根链接）和特殊文件（FIFO/socket/设备）。读目录时过滤隐藏临时文件和特殊项。
- PUT/COPY 写入与目标同目录的隐藏 `.w4-exchange-upload-*.part`；只有完整 body、
  Content-Length 匹配、请求 context 未取消且 generation 仍当前时才 `fsync` + 原子
  rename。断线、处理中途关闭、关闭服务或启动残留都不得形成最终文件；启动会清理
  隐藏残留。目录改名、MOVE Overwrite:F 冲突和并发同名的 DAV 临时锁冲突均按标准
  WebDAV 返回 412/423。标准 PUT 对已存在文件是原子替换（Nextcloud 文件编辑所需）；
  R49 Python 文件系统的 no-replace 建议不作为此真实 WebDAV 端点的协议语义，原子性、
  无半文件和锁冲突由本轮测试覆盖。此差异在报告中单列。
- TLS 最低 1.2；只加载显式证书文件，检查证书有效期和 SAN；Nextcloud plan
  `secure=true`、`tls_verify=true`，未提供关闭验证的配置。生产需要把站点/内部 CA
  放到 Nextcloud 证书信任和本 Service 的 TLS Secret 中；临时测试用一次性 CA，绝不
  使用真实凭据。
- DAV 服务无 outbound 需求；DAV NetworkPolicy 仍只允许 cloud 源到 8443 且
  `egress: []`。`lab-cloud` 侧的生成对象只选中已配置的 Nextcloud 标签，egress 保留
  到本用户 DAV Pod 的独立 TCP 8443 项，并追加独立 DNS 项：同一个 `to` peer 同时有
  `namespaceSelector: kubernetes.io/metadata.name=kube-system` 与
  `podSelector: k8s-app=kube-dns`，端口仅 UDP/TCP 53。没有放行全网、其他 Namespace、
  DAV DNS 或其他 Pod；没有修改中央 default-deny 或既有 policy。`verify` 拒绝 DNS 项
  丢失、peer 放宽、端口错误或 8443 选择器变化。

### 受控发布器边界

Deployment 名称必须是 `exchange-dav-<storage_id>`，Pod 标签固定为
`app=lab-exchange-dav`、`lab.example/storage-id=<storage_id>`，并带当前可信
`lab.example/exchange-generation=<十进制字符串>`；原 generation 注解保留。
Deployment/Service/NetworkPolicy 的稳定选择器仍是前两个标签，代次不进入任何 selector，
以便 Service/网络策略继续选中 Pod。`verify` 同时检查 Pod 模板标签、注解和选择器。
Service 选择器使用同一稳定标签；Pod 的额外 generation 标签不影响匹配。
`automountServiceAccountToken: false`，无 `hostPath`、无 hostNetwork、无 privileged，
容器只 drop ALL、read-only root、非 root UID/GID=本人的 `posix_uid`，资源为
requests 100m/128Mi/64Mi、limits 250m/256Mi/128Mi，单副本、Recreate，仅挂本人 PVC 和
两个只读 Secret（auth/TLS）。W1 负责独立卷/绑定证据；W3 的准入必须使普通工作区不能
创建同名 Service/带这些标签的 Pod、不能使用他人卷或读取 auth Secret；本模块不修改
W3。R50-14 正式试点的 LimitRange 最低请求为 cpu 100m、memory 128Mi，DAV 请求固定
在其最低值（再加 ephemeral-storage 64Mi）；旧的 50m/64Mi 请求和越界 limits 由
`verify` 拒绝。bootstrap 容器属于 W1/Runtime 的允许范围，不在本模块修改范围。
启用清单必须带上述 compute nodeSelector，镜像必须是指定仓库的不可变 `sha256:`
摘要。当前没有真实集群标签验收，发布前需用提供的 Pod JSON 核验工具复核。

## 构建与启动

```bash
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH
export GOPROXY=off GOTOOLCHAIN=local
CGO_ENABLED=0 go build -trimpath -o bin/exchange-dav ./cmd/exchange-dav
docker build -t lab.local/lab-exchange-dav:local .
```

`Dockerfile` 使用 `FROM scratch`，二进制静态编译，默认非 root UID 65532；Pod 的
`securityContext.runAsUser/runAsGroup` 会覆盖为绑定本人的 POSIX UID。镜像构建前先
核对本地 Go 缓存/架构；不下载镜像或依赖。无 shell、无包管理器、无 setuid。

manifest 里以 `args` 传入：`--listen=:8443`、`--data-dir=/data`、auth/TLS 路径、
`--expected-uid=<posix_uid>`、`--expected-fstype=nfs4`、
`--expected-source=<volume_handle>`。交换卷
`volumeMount` 必须带 `subPath: files`。测试用 `--mountinfo-file` 必须显式设置
`W4_EXCHANGE_TEST_MOUNTINFO=1`；生产 Deployment 不设置。

## 生成、核验、撤销、回滚

所有命令在云候选目录运行；`python3 -IB`。`C` 默认中央只读树，`QA_DIR` 为现有中央
隔离 Nextcloud 缓存。

```bash
# 默认关闭：写禁用 plan，不生成 auth/manifest
python3 -IB tools/exchange_ctl.py render --fixtures tests/fixtures.json \
  --storage-id 11111111111111111111111111111111 \
  --options examples/options.disabled.json --out /tmp/w4-disabled

# 启用候选；options 必须 enabled/tls_verify 严格 true/false
python3 -IB tools/exchange_ctl.py render --fixtures tests/fixtures.json \
  --storage-id 11111111111111111111111111111111 \
  --options examples/options.active.json --out /tmp/w4-state
python3 -IB tools/exchange_ctl.py verify --state /tmp/w4-state \
  --fixtures tests/fixtures.json \
  [--pvc-json pvc.json --pv-json pv.json --cloud-pod-json cloud-pod.json]
python3 -IB tools/exchange_ctl.py rotate --state /tmp/w4-state
python3 -IB tools/exchange_ctl.py revoke --state /tmp/w4-state
python3 -IB tools/exchange_ctl.py rollback --state /tmp/w4-state --to-generation 1
```

- `verify` 检查 fixture/ready、claim、UID、容量 10 GiB、canonical URL、root、TLS/共享/
  readonly 布尔、auth 只有 hash、凭据文件 0600、manifest 的安全与最小资源；传 PVC/PV
  时还必须核对 PVC UID、Bound、class、RWX、PV claimRef UID、`driver.longhorn.io`、
  `volumeHandle`、Retain；传 Pod JSON 时核对实际 cloud 标签。
- `revoke` 推进 generation、将 auth 置 disabled、移除控制端明文凭据、保留 PVC/数据，
  写明确处置 action 和上一代快照；它不删除卷、不触碰 home/论文/公共库。Nextcloud
  mount 以 `nextcloud_external.py remove` 删除；旧凭据、生成中的上传和运行中会话在
  Go 侧立即拒绝/丢弃。`rollback` 显式恢复指定已保存 generation，不隐式恢复权限。
- Nextcloud 操作（在受控 Nextcloud 服务器上）：

```bash
python3 -IB tools/nextcloud_external.py --php /path/php --occ /path/nextcloud/occ \
  apply --state /tmp/w4-state
# apply -> verify -> refresh -> remove
python3 -IB tools/nextcloud_external.py ... verify --state /tmp/w4-state
python3 -IB tools/nextcloud_external.py ... refresh --state /tmp/w4-state
python3 -IB tools/nextcloud_external.py ... remove --state /tmp/w4-state
# 旧状态只有实际回读、没有绑定记录时，显式核对 mount id 后采用；不删除/不撤 scope
python3 -IB tools/nextcloud_external.py ... adopt --state /tmp/w4-state --mount-id 982
```

- mount 以系统 external storage 创建，`applicable_users` 恰好是绑定本人的 Nextcloud
  UID，`applicable_groups=[]`，名称固定“我的实验文件”；不创建分享。apply 只把密码
  作为受控 OCC 的瞬时参数，代码不打印/不写日志；随后设置 `readonly=false`、
  `enable_sharing=false`、`filesystem_check_changes=1`，并执行一次 `files:scan`。
  创建回读成功后立即写 mode-0600 的 `nextcloud-mount.json`；若 OCC 创建回执丢失但
  回读恰好出现唯一精确 mount，也按同一绑定采用，不重复创建。绑定中的 storage 必须是
  实际 `OC\Files\Storage\DAV`、旧中央回读别名 `OCA\Files_External\Storage\DAV` 或
  `OCA\LabExchangeDav\Storage\ExchangeDAV`，不再用字符串包含 `DAV` 判断。
- `verify` 回读实际 storage 类型与 plan backend 一致、password auth、host/root、HTTPS、share/readonly
  选项、applicable 用户；单账号还核对绑定和 `single-account.json`；`refresh` 执行
  一次受控 `files:scan` 并返回耗时。生产
  Nextcloud 的 CA 信任需按站点配置，测试用临时 CA；不得关闭 TLS 验证。
- 删除以 `nextcloud-mount.json` 的 mount ID、用户、无组、精确后端、host/root、HTTPS
  和当前 plan generation 为授权；还必须不存在同名（含 global/组）的其他 mount。异常
  时先回读，不发出 delete 或 `lab_exchange_dav:revoke`。删除成功/回执丢失后回读确认
  目标 ID 不存在；若同用户仍有任何 scoped/新 mount，保留而不是撤销其 scope。旧状态
  缺少绑定记录时不删除、不撤 scope，按上面的 `adopt` 显式建立绑定。

## 单账号撤权与 DAV 清退

`tools/exchange_revoke.py` 将现有 `exchange_ctl.py revoke` 接到一个可恢复的流程，
不导入或执行中央 `scripts/operations/exchange_revoke.py`。调用方注入以下适配器
（均必须带有界 `timeout`）：

- `publish_disabled(auth)`：只 patch 本用户 `exchange-dav-auth-<sid>` Secret；
  `confirm_disabled(expected, old_credential)` 回读 Secret 的 identity/generation/
  hash，并确认**所有就绪 DAV 副本**都读取该禁用代次、原 Basic 凭据被拒绝。
- `list_mounts`/`delete_mount`：Nextcloud OCC 精确读取和按 mount id 删除本用户
  “我的实验文件”；同名但不同 mount id 的挂载视为重建冲突，不删除。
- `disable_account`/`confirm_account_disabled`：只在显式 `full_account=true` 时
  禁用绑定 `nc_uid`，并验证旧 Nextcloud 会话失效；默认 false，交换区单独撤销绝不
  触碰账号、Documents 或其他 Nextcloud 功能。
- `retire_dav`/`confirm_dav_retired`：按精确名称/UID 删除本用户 DAV Deployment、
  Service 和 auth Secret，确认 Deployment/Service/Secret 均不再存在且没有 Pod 仍
  挂载 `exchange-<storage_id>`；不删除 PVC、PV、home、数据或备份。

流程顺序固定为：生成 revoked 代次并保存控制侧快照 → 仅全账号场景先停用 Nextcloud
账号并确认旧会话 → 发布禁用 auth 并确认 Secret 与实际就绪副本均拒绝旧凭据 → 确认
后立即删除精确 mount 并回读 → 清退 DAV/Secret → 确认服务不持卷、活跃凭据不存在。
**不会先卸载再保留旧凭据**；交换区单独撤销的 500/错误窗口仅限于禁用代次被实际
读到到 mount 被删除之间的有界确认时间，确认通过后不等待下一轮才删除。全账号禁用
先使旧会话失效，再走同一 DAV 顺序。
禁用 auth 后 `/healthz` 为 503，但 `/readyz` 和 `/livez` 保持 200，避免 readiness
摘除 Pod 或 liveness 重启造成额外窗口；确认仍必须等待 Secret 投射到所有期望副本并
逐一验证旧凭据被拒。

编排器记录 `exchange-revoke-<generation>.json` 和 `.exchange-revoke.lock`，字段
包含完整 grant、phase、attempts、confirmed steps、pending step 和最后错误；
同名 job 按中央语义使用有界延迟重试（默认 `(0.25, 1, 3)` 秒），耗尽后保留
`attention` 并抛出 `RevokeIncomplete`，不自动重新授权。任何 `storage_id`、
`coder_uuid`、`nc_uid`、`posix_uid`、generation、claim、pvc_uid、volume_handle、
namespace、host/root、backend、mount id 或 full_account 变化都抛 `Conflict` 并停止
对新对象的写操作；旧 job 不可作用于重新授权后的代次。`timeout` 和 `poll` 控制每步
确认窗口。

`_mount_state` 用实际 OCC 回读的 storage 类型精确区分 `lab-exchange-dav` 和原有普通
DAV（不再做 `DAV` 子串包含），并核对专属用户、无组、password auth、HTTPS、
host/root、auth 机制和 mount ID；同名新 ID、重复 ID、组变化、普通 DAV 替换定向
后端、旧授权重放都停止。单账号 plan 必须有与 plan generation、可信 plan 记录、
`single-account.json`、mount ID 和 backend 匹配的 `nextcloud-mount.json`；双人旧
plan 缺省 `dav` 且没有绑定的旧状态继续兼容（若存在绑定也会校验）。R50-12 旧 journal
缺少 `backend` 字段时按当前已核对 plan 补全后再做同一 grant 比较，已完成重放仍不
重新发布/删除/清退。删除回执丢失的同一 grant 重试不重复 delete/retire。

已完成事件的重复执行先校验锁内 plan/grant/generation/volume/journal 和当前
read-only 状态（auth disabled、无活跃控制器凭据、mount 不存在、Deployment/Service/
auth Secret 均不存在且无 Pod 持卷），然后直接返回 complete：不重新发布 Secret、
不重复删除 mount、不重复清退 DAV、不要求恢复旧密钥。因此即使
`purge_old_credentials=true` 已清掉快照凭据，同一事件仍可安全重放。若旧凭据已清但
journal 尚未写 complete（或 DAV 已实际清退而回执丢失），只有当前 DAV 退休证据严格
成立且 mount 不存在时才从当前状态收尾；DAV 仍可能持卷而旧密钥缺失时抛 `Conflict`，
不弱化未完成撤权的旧凭据失效证明。替换 mount 或重新授权同样只报冲突、不写新对象。

观测校验同时要求类型严格：`confirm_dav_retired` 的三个存在标志必须是显式布尔
`false`，`pods_holding_claim` 必须是非布尔整数 `0`；`confirm_disabled` 的副本计数
必须是非布尔整数、旧凭据状态必须覆盖全部期望副本；`confirm_account_disabled` 的
`disabled`、旧会话状态和对照状态也做严格类型/取值检查。缺失字段、`null`/未知值、
额外未知字段、读取异常或超时都不能确认为完成。

默认 `purge_old_credentials=false`，保留显式 generation 快照以支持受控回退；活跃
`nextcloud-credential.json` 已由 `revoke_state` 删除，DAV auth Secret 由清退适配器
删除。最终下线可显式传 `purge_old_credentials=true`，清掉快照中的旧
`nextcloud-credential.json`/`auth.json`，此后旧代次不能恢复（不是默认自动行为）。

### 适配器最小权限

生产适配器应按本用户命名空间和精确对象授权，不得使用共享 builder、`cluster-admin`
或整类资源权限。示例 K8s Role（namespace-scoped，`<sid>` 为本用户 storage_id）：

```yaml
kind: Role
metadata:
  namespace: coder-u-<coder_uuid>
rules:
- apiGroups: [""]
  resources: ["secrets"]
  resourceNames: ["exchange-dav-auth-<sid>"]
  verbs: ["get", "patch", "delete"]
- apiGroups: ["apps"]
  resources: ["deployments"]
  resourceNames: ["exchange-dav-<sid>"]
  verbs: ["get", "delete"]
- apiGroups: [""]
  resources: ["services"]
  resourceNames: ["exchange-dav-<sid>"]
  verbs: ["get", "delete"]
- apiGroups: [""]
  resources: ["pods"]
  verbs: ["get", "list"]
```

不授予 Secrets list/watch、Deployment/Service create/update、Pod exec、PVC/PV 写入或
其他名字空间权限。Nextcloud 侧只用受控 OCC 对精确 mount id 做
`files_external:list/delete`；`user:disable` 仅限 `full_account=true` 的绑定用户，
不运行全局用户清理、共享 builder 降权或 `--all` 删除。Secret patch 必须带
resourceVersion 条件；确认必须检查所有就绪副本，旧凭据未被拒绝、就绪副本未更新或
Secret 尚未投射时只能重试/阻塞，不能卸载或清退。

单测与隔离 Nextcloud 命令：

```bash
python3 -IB -m unittest discover -s tests -p "test_revoke.py" -v
python3 -IB -m unittest discover -s tests -p "test_http.py" -v
python3 -IB -m unittest discover -s tests -p "test_nextcloud.py" -v
python3 -IB -m unittest discover -s tests -p "test_nextcloud_targeted.py" -v
python3 -IB -m unittest discover -s tests -p "test_single_account.py" -v
python3 -IB -m unittest discover -s tests -p "test_mount_binding.py" -v
```

## 测试

```bash
cd deploy/coder-candidate/r50/cloud
bash test-local.sh
# 另按任务要求：
go test ./... -count=1
```

`test-local.sh` 检查 Go、Python、PyYAML/requests、openssl、curl、临时 Nextcloud 缓存；
离线 `GOPROXY=off GOTOOLCHAIN=local`；跑 Go 单测、构建，再跑 Python 单测/协议/临时
Nextcloud 联调；所有测试创建自己的临时证书、SQLite/Nextcloud、数据目录和 Pod 配置，
`finally`/tearDown 清理，脚本退出时删除生成的二进制。未下载依赖。

覆盖：

- 真实 loopback HTTPS：OPTIONS、PROPFIND、GET、PUT、MOVE、DELETE；4 MiB 流式读写；
  MOVE Overwrite:F 412、并发同名 DAV 临时锁 423 且最终文件完整；目录改名；断线半
  上传；SIGKILL 中途关闭后重启无最终文件/无残留；generation 轮换时 in-flight 上传
  不发布；旧凭据 401；FIFO、跨根 symlink 拒绝；两服务/两账号隔离；默认挂载门拒绝
  非挂载目录。
- 生成/核验测试覆盖：compute nodeSelector；受控不可变镜像摘要、占位符/浮动标签
  拒绝、合成 `image_test_only` 标注；cloud NetworkPolicy 保留 8443 目标并新增
  同 peer 的 kube-system + k8s-app=kube-dns UDP/TCP 53 规则，拒绝缺 DNS、宽泛
  peer/Namespace、错误端口；DAV 仍无 egress。
- `test_revoke.py` 覆盖撤权编排：Secret/实际就绪副本旧凭据确认在卸载前完成、超时
  重试与 attention 续作、同名重建冲突、过期代次/换卷/错误 Secret 身份冲突、全账号
  开关只在显式 true 时停用、control 用户不可用即冲突、DAV 清退超时和重复幂等。
  `test_http.py` 另验证编排器中断在途上传且无半成品并停止本地服务；
  `test_nextcloud.py` 用隔离 Nextcloud 验证挂载移除、Documents 保留、全账号停用后
  旧会话失效和另一用户仍可用。
- `test_revoke.py` 新增单账号绑定撤权：普通 DAV 同 ID 替换、同名新 ID、重复挂载、
  用户组变化、错误 auth/HTTPS、新授权、绑定缺失、旧 journal 缺 backend、删除回执
  丢失重试、完成后重放；旧 journal 与旧双人无绑定路径仍兼容。
- `test_mount_binding.py` 用合成 OCC 覆盖 `nextcloud_external.remove` 的正例和全部
  异常（绑定缺失、普通 DAV 同 ID、同名新 ID、重复、组变化、新授权、剩余不同名
  scope、删除/创建回执丢失、adopt、双人旧状态 adopt）；异常断言没有 delete 或
  scope revoke。
- `test_single_account.py` 覆盖单账号正例、fixture 单条兼容、CLI 输出无凭据、
  missing/multiple/revoked 记录、测试选项/禁用/非固定生产摘要、身份/namespace/
  卷/generation 漂移、`verify-single` 拒绝漂移，以及原有双人入口仍拒绝单条 fixture。
- `test_nextcloud_targeted.py` 在隔离 Nextcloud 34 中保持
  `allow_local_remote_servers=false`、`verify=true`：先验证原生 `dav` 挂载被
  “local access rules”拒绝，再安装并启用 `lab_exchange_dav`，以生产单账号 plan
  验证真实列目录、上传、下载、无关账号 `nc-2` 不看见、后台 `files:scan`、Web 页面
  和 WebDAV 请求、代理只排除精确 host、错误证书被拒、非目标地址/错误 port/root
  被 app 拒绝；先走 `nextcloud_external.remove`（旧 plan 撤销）再 rollback/重新
  apply，走 `exchange_revoke`（含 app 监听自动 scope 清理、Documents 和共享库），
  并验证删除一个仍有其它同用户 scoped mount 时保留 scope。测试用临时
  CA、临时 SQLite、临时 Nextcloud、临时数据目录；只存在测试专用
  `W4_EXCHANGE_TEST_RESOLVE` 精确 host→回环映射，生产不设置。
- Go 单测覆盖严格 auth JSON、generation、挂载解析、精确挂载点、COORDINATOR-R50-
  REVIEW-03 的两节点实测行（mount 点改为 `/data`）及卷根反例、`root=/`/`root=/files`
  两种等价格式、来源前后缀/路径混淆/重复 files/多一级/错目录/错 fstype/缺挂载/重复
  记录、数据目录 UID/0700、lost+found 不可读失败、路径穿越、symlink、FIFO、目录
  rename、临时文件清理、半上传和撤销。
- 临时 Nextcloud 34.0.6（central `integration_test.Case`，只读仓库/缓存，不改中央
  文件）：创建 `nc-1`/`nc-2` 合成账号；用临时 CA、`curl.cainfo`、临时 SQLite；挂载
  “我的实验文件”，验证只有绑定用户看见；workspace 写入 → OCC refresh → Nextcloud
  读回（目标 <30 秒）；Nextcloud 写 → 工作区侧可见；一个一次性工作区写入进程退出
  后 Nextcloud 仍可读到最后文件；撤销 generation 后旧挂载访问被拒、health 503、删除
  挂载后入口消失、PVC 数据保留；rollback 后重新挂载和读取。
  原有双人 Nextcloud 夹具只按测试目的启用 `allow_local_remote_servers`、导入临时 CA
  到其信任存储、设置临时 `default_certificates_bundle_path`，并给 PHP 进程加
  `curl.cainfo` 后重启；没有设置 `verify=false`，生产 CA 仍需现场配置。该全局本地
  地址例外只属于原有的双人兼容夹具；R50-12 的定点测试全程保持全局 false，验证的是
  默认关闭应用和精确 scope，生产不能照搬任何测试全局开关。原有实测中手工 scan 前
  直接读 Nextcloud 已返回 200，随后 refresh 工具 `files:scan` 为 0.25 秒（目标
  30 秒）。
- 当前测试没有真实集群、Longhorn NFS、真实 Nextcloud 数据库/凭据、真实 OIDC、
  跨节点一致性、卷满、备份恢复或生产 CA；`--mountinfo-file` 成功路径是隔离
  mountinfo 夹具，但测试使用中央现场报告记录的两节点 `root=/` +
  `host:/<handle>/files` 行（mount 点改为 `/data`）及其卷根反例。真实 NFS 挂载门、
  目录属主/0700、W3 准入由统筹现场验收。

## 依赖与失败边界

- 依赖 W2 的身份/撤权（`fixtures.json` 的六字段、enabled、单调 generation）；W4
  不自行创建绑定或读取学生自报。
- 依赖 W1 的 `exchange-<storage_id>` PVC/PV（class `lab-exchange-longhorn`、两副本、
  Retain、10 GiB、RWX、CSI `driver.longhorn.io`、真实 PVC UID/claimRef UID/
  volumeHandle）以及初始化后的 `files` 子目录（属主为绑定 UID、0700）。本模块只读
  观察并核验，不创建/删除卷或初始化目录；`verify` 的 PVC/PV 输入是显式合成样例，
  真实对象由 W1/统筹提供。
- 依赖 W3 的配额、工作区 `/exchange` 挂载、准入与撤销动作；普通工作区不能伪造 DAV
  标签/使用他人 PVC/读取 auth Secret。没有 W3 准入和真实卷证据时，本候选不能宣称
  已完成生产接入。
- 失败时：服务启动门失败不监听；TLS/挂载/证书错误退出；上传永不发布半文件；凭据
  轮换/撤销旧请求被拒；Nextcloud 工具无法回读挂载即报错；`test-local.sh` 缺依赖或
  隔离 Nextcloud 缓存时退出 2，不会把跳过当成通过。

## 回退

1. 停止写：先删除 Nextcloud external storage（`nextcloud_external.py remove`），
   并将 auth 置 disabled/推进 generation（`exchange_ctl.py revoke`）；核验 Nextcloud
   入口消失、旧访问 401、health 503。
2. 受控删除该用户的 DAV Deployment/Service 与两个 NetworkPolicy；**保留** PVC、
   PV、数据与备份，不改 home/Documents/论文/公共库。必要时回滚到上一代 auth/mount
   快照（`rollback` + 重新 apply），但须按当前撤权状态显式决定，不能自动恢复权限。
3. 该模块默认关闭，旧用户不生成 plan/manifest、不创建 mount；不存在全局开关或
   跨用户总目录。W3 的删除/停机流程仍负责工作区侧 `/exchange` 挂载处理。
4. R50-12 的 Nextcloud 应用是独立的默认关闭层：先删除 mount 并确认
   `lab_exchange_dav:list` 为空，再按需 `occ app:disable lab_exchange_dav` 移除应用；
   始终保持 `allow_local_remote_servers=false`。该回退不删除交换卷、Documents、
   共享库或 Nextcloud 账号。

## 未实测范围

真实双节点 Longhorn RWX/NFS、跨节点一致性和刷新、真实 Kubernetes admission/RBAC、
真实 cloud Pod 标签与 NetworkPolicy 生效、真实 Nextcloud CA/数据库/凭据、真实账号、
生产卷满/备份恢复/凭据轮换/服务重建、其他 DAV 客户端与浏览器 UI 重排。以上由统筹
现场验收，不以本模块的合成/回环证据声称通过。R50-12 的 Nextcloud 应用已在临时
Nextcloud 34 中真实安装/启用并完成文件操作，但未在真实生产 Nextcloud 上验证签名
安装、真实集群 DNS、生产代理和真实证书轮换；重定向禁令由代码和 handler 设置保证，
未在隔离测试中构造实际 302 响应；`sendRequest()` 明确 fail closed，Files External
当前 GET/PUT 路径不使用它；`W4_EXCHANGE_TEST_RESOLVE` 只是隔离解析映射，生产必须
为空。
