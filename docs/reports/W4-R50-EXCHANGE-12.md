# W4 R50 第十二轮：单账号定点入口与隔离 Nextcloud 窄范围访问

日期：2026-12-20。源码提交 **`9da79407`**；起点 **`6c29c133`**。中央只读参考
`0974e426`、`COORDINATOR-R50-PILOT-11.md` 及 `scripts/operations/exchange_*.py`。
只修改 `deploy/coder-candidate/r50/cloud/` 与本报告；未修改中央、W1/W2/W3、模板、
论文、门户或其他工作树，未访问真实集群、真实账号、Secret、NAS，未发布、推送或
使用 sudo。

## 1. 显式单账号渲染/校验入口

- 新增 `exchange_ctl.py render-single` 与 `verify-single`，默认的双人 `render`/
  `verify` 不变。`render-single` 只接受一份 ready 记录（单个对象或长度为 1 的
  fixture 列表）和一份独立的 expected binding/namespace/exchange；expected 必须
  带完整身份和 `pvc_uid`/`volume_handle` 可信卷锚点。
- 明确拒绝：记录缺失/为空/多条；已撤销或 disabled；`mode`/`revocation` 预写；
  `image_test_only=true`；`test_nextcloud_base_url`；禁用 options；非固定生产摘要；
  binding/namespace/claim/posix_uid/pvc_uid/volume_handle/generation 任一漂移。
  测试覆盖错人、换 PVC UID/volume、旧代次和非目标 namespace。
- 单账号使用 `nextcloud_backend=lab-exchange-dav`、`local_access=targeted`；不创建
  第二个用户，不写 pending/revoked 状态。`single-account.json` 只包含 expected
  身份/卷、生产 image、backend/host/root，以及 `verify_single`、app 安装/启用、
  scope allow/revoke、`nextcloud_apply`/`verify`/`remove` 和 `revoke` 指令。
- 单账号生产 image 固定为
  `lab.local/lab-exchange-dav@sha256:5224fcd3e2c496df7c6b013942bef7f88811903644d3baac0649e53380685bed`；
  `examples/options.production.json`、`examples/single-record.json` 和
  `examples/single-expected.json` 给出受控样例。只改测试 `b…` 摘要、浮动 tag、
  `image_test_only=true` 或其它 64 位摘要都会拒绝。
- `verify-single` 复核 record/expected、plan 的 binding/exchange/namespace、生产
  image、targeted backend 和 artifact；撤销后的 revoked plan 仍可校验。artifact 和
  CLI 输出均不含 password；测试还从真实生成的 credential 文件确认其明文不出现在
  stdout、`single-account.json` 或 `plan.json`。
- 原有双人 `render`/`verify`/`rotate`/`revoke`/`rollback` 保留；`rotate` 保留
  targeted backend，`revoke` 保留单账号标记并删除活跃控制器凭据。

## 2. NC34 实际路径与原生能力结论

在隔离缓存的 Nextcloud 34.0.6 源码中核实：

- `lib/private/Files/Storage/DAV.php:139` 的 `init()` 构造
  `Sabre\DAV\Client`，`propfind()`（294）、`getDirectoryContent()`（885）及
  mkdir/delete/move 等使用该 Sabre 客户端直接 cURL；这条路径不检查 Nextcloud 的
  全局本地地址策略。
- `fopen()`（372）的 GET 和 `uploadFile()`（525）的 PUT 使用
  `IClientService`；`lib/private/Http/Client/Client.php:158` 的
  `isLocalAddressAllowed()` / `preventLocalAddress()` 在全局
  `allow_local_remote_servers=false` 且没有 per-request
  `nextcloud.allow_local_address=true` 时拒绝本地目标。核心 `dav` backend 没有
  per-mount/per-host 本地地址开关。
- 隔离测试在全局 false 下创建原生 `dav` 挂载到回环，读取得到 HTTP 500：
  `Host "127.0.0.1" violates local access rules`。因此没有可用的原生窄范围路径；
  本轮交付最小的默认关闭 Files External 应用，而没有使用全局 true、全局 URL
  放行、`.svc`/网段放行或关闭证书验证。

## 3. 默认关闭的 Nextcloud 应用

- 新增 `nextcloud/apps/lab_exchange_dav`：默认未安装/未启用；安装后 allowlist 为空
  （`lab_exchange_dav:list` 为 `[]`）。后端 identifier 为 `lab-exchange-dav`，仅
  Files External 管理员可见；未改 Nextcloud 核心、OIDC 或现有 `dav` backend。
- 命令接口：`lab_exchange_dav:allow`、`revoke`、`list`。scope 精确校验
  Nextcloud 用户 = DAV 用户、服务名
  `exchange-dav-<32hex>.coder-u-<uuid>.svc`、端口 8443、host path `/<nc_uid>`、
  root `/<storage_id>`；每用户最多一个 scope，重复/不同 scope 报错。存储构造时
  再次核对 owner、DAV 用户、host 和 root；`secure=true` 且 `verify=true` 是硬要求。
- 请求边界：只对精确 HTTPS host:8443 + 根路径的 Nextcloud HTTP 请求加
  `nextcloud.allow_local_address=true`，禁用重定向，固定实例证书 bundle，保留
  主机名验证；其它 URI 直接抛 `LocalServerException`。Sabre 客户端同样禁用
  `CURLOPT_FOLLOWLOCATION`，只把精确服务名加入代理排除列表。PSR `sendRequest()` 在
  该包装上 fail closed；Files External 当前 GET/PUT 使用 get/put。
- `nextcloud_external.py apply` 对 targeted plan 先 allow scope 再创建 mount，创建
  失败会尽力 revoke；`verify` 核对精确 scope，`remove` 删除 mount 后再次 revoke。
  应用监听 `StorageDeletedEvent` 自动撤销 scope；应用/命令缺失、scope 不匹配、
  创建或回读失败都使 apply 失败，不退回核心 `dav`。双人 plan 仍使用 `dav`。
- 生产环境使用真实集群 DNS、真实证书和真实代理；测试专用
  `W4_EXCHANGE_TEST_RESOLVE=<精确host>:8443:127.0.0.1` 只用于无集群 DNS 的隔离
  Nextcloud，应用只接受与当前 scope host/port 一致且目标为 127.0.0.1 的值。该变量
  不是部署接口，生产必须为空。除该隔离解析映射外，测试真实运行 Nextcloud、Files
  External 应用、TLS、临时 CA 和 exchange DAV，没有用 mock 替代 Nextcloud 或
  DAV。

## 4. 验收结果

在 `/home/jay1an/coder/worktrees/w4-round6-joint` 执行：

```bash
cd deploy/coder-candidate/r50/cloud
bash test-local.sh
python3 -IB -m unittest discover -s tests -p "test_single_account.py" -v
python3 -IB -m unittest discover -s tests -p "test_nextcloud_targeted.py" -v
go vet ./...
git diff --check 6c29c133 HEAD
```

- `test-local.sh`：退出 **0**；Python **50 tests OK**，耗时 **173.700 秒**。新增
  8 项单账号测试和 2 项隔离 Nextcloud targeted 测试；原有 40 项回归全部通过
  （含双人 fixtures、隔离 Nextcloud 全局 true 兼容路径、撤权清退和 rollback）。
- 单账号专项：**8 tests OK**；覆盖正例、单条 fixture 兼容、CLI 无凭据、缺记录/
  多记录/撤销记录、测试选项/禁用/固定镜像摘要、身份/namespace/卷/generation
  漂移、verify 拒绝漂移以及双人入口仍要求两条 fixture。
- targeted Nextcloud：**2 tests OK**，约 91.5 秒；全程断言
  `allow_local_remote_servers=false`。原生 `dav` 回环挂载得到 local access rules
  拒绝；安装并启用应用后，真实临时 Nextcloud 完成列目录、GET、PUT、后台
  `files:scan`、Files Web 页面和 WebDAV 请求；`nc-2` 看不到挂载；Documents 与
  共享库 `datasets/existing.txt` 可读；设置了错误代理后目标仍可访问而其它配置保持；
  使用不受信任 CA 的证书被拒绝；非目标地址、错误端口、错误 root、错用户路径被 app
  拒绝；删除 mount 后 scope 为空，随后 Documents/共享库仍可读；测试全程未把控制器
  明文凭据写入日志、报告或 manifest。
- Go：`go test ./... -count=1` 通过；`go vet ./...` 退出 **0**；全部 app PHP 文件
  `php -l` 通过。`git diff --check 6c29c133 HEAD` 在报告提交后复跑（见提交记录）。
- 本轮未运行中央完整 edges/joined，也未操作真实集群；所有 Nextcloud、SQLite、
  CA、证书、SQLite/DB 和 DAV 数据都在临时目录中创建并清理。

## 5. 未覆盖事项与剩余风险

- 未在真实生产 Nextcloud、真实账号、真实集群 DNS/代理、真实内网 CA 或签名/打包
  后的 app 安装上验证；`app:enable` 只在临时 Nextcloud 34 中以本仓库源码目录完成。
- 重定向禁令由 Sabre/Nextcloud 客户端的 handler 设置保证，隔离测试没有构造实际
  302 响应链；代理测试只验证了精确目标在错误代理下仍可访问，没有真实生产代理。
- `W4_EXCHANGE_TEST_RESOLVE` 是测试专用解析映射，必须保持生产为空；它只针对当前
  scope 的精确 host/port 和 127.0.0.1，不等于生产 allowlist。生产依赖集群 DNS。
- 核心 `files_external:verify` 没有绑定 Nextcloud 用户上下文，会因缺少 owner 而
  fail closed；受控接口是 `nextcloud_external.py verify` 和实际用户挂载，不宣称
  核心 verify 命令已验证。
- 单账号 `rotate`/`rollback` 的专门 pilot 测试未新增；原有接口保留，`rotate` 保留
  targeted backend，单账号代次变化后 `verify-single` 会按预期拒绝旧 expected，
  需要新的 record/expected。生产镜像摘要硬编码为本周期的固定摘要，中央若更新摘要
  需同步修改本模块。
- 未覆盖真实生产证书轮换、OIDC、跨节点一致性、卷满、备份恢复或真实账号撤权；
  这些仍由统筹现场验收。

## 6. 回退方式

1. 代码回退：`git revert 9da79407` 并回退本报告提交，只恢复代码。
2. 现场先删除该用户的 Nextcloud external mount（自动或显式 revoke scope），确认
   `lab_exchange_dav:list` 为空；必要时 `occ app:disable lab_exchange_dav` 并移除
   app 目录。始终保持 `allow_local_remote_servers=false`。
3. 保留 exchange PVC、`files`、Documents、共享库和 Nextcloud 账号；DAV
   Deployment/Service/auth Secret 清退由原有 `exchange_revoke.py` 流程负责，不能
   通过回退重新授权旧代次。
4. 单账号试点的状态文件含控制器明文 credential（0600）；回退后按原有策略保留或
   显式清退，不能复制到日志、manifest、报告或工作区。

## 7. 提交

- 代码：`9da79407`（`R50-12: add targeted single-account Nextcloud DAV access`）。
- 报告提交：本文件所在提交。
