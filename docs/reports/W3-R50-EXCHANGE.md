# W3 R50 · Runtime 配额、准入与 Coder 工作区交换区

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `5d437122` |
| 源码提交 | `2f65e6db` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE.md` |

改动仅位于：

- `services/lab-runtime/internal/{policy,desired,decision,project,controller,admission}/`
- `services/lab-runtime/cmd/lab-runtime/main.go`
- `deploy/coder-pilot/workspace/{main.tf,tests/r50_exchange.tftest.hcl}`
- 本报告

没有修改中央文件、W1/W2/W4 候选目录、线上服务、真实数据或凭据。所有测试使用合成
对象、临时目录和 mock Terraform provider。

## 接口与数据流

共用接口按中央 `docs/coordination/workers/r50-exchange/fixtures.json`；为离线测试
复制到 `services/lab-runtime/internal/policy/testdata/r50_exchange_fixtures.json`
（合成 ID）。

- `policy.DesiredState` / `decision.Constraints` 增加可选 `exchange` 对象，字段与样例
  一致：`storage_id, claim, posix_uid, capacity_bytes, generation, phase, pvc_uid,
  volume_handle`。缺省时省略，旧协议/旧用户不变。
- 校验：32 位小写 storage_id、`exchange-<storage_id>` claim、10 GiB
  (`10737418240`)、正整数 generation、UID 范围 1000..2147483646、UID 与 Home
  UID 一致、未知 phase 拒绝、pending 必须无 PVC/handle、ready 必须有两者、重复
  storage/claim 拒绝；决策同时接受顶层的 `exchange` 作为 constraints 缺省值。
- 控制器只校验 ready 的实际绑定：PVC UID、namespace owner、PV claimRef
  namespace/name/UID、`driver.longhorn.io`、真实 `volumeHandle`、capacity、class
  `lab-exchange-longhorn`、RWX、Retain、Bound 与 Home UID。校验失败不投影 namespace
  或工作负载；pending/revoked 不校验新卷、不创建/删除 PVC。
- `project.UserObjects` 只为每人增加一份交换 claim 配额和一份 DAV Pod 资源预留，
  与工作区数量无关；namespace 写入 exchange claim/phase/generation/PVC UID/
  volumeHandle 注释。W3 不生成 exchange PVC/PV（由 W1 生成）。
- 配额增量：+1 PVC、+10 GiB storage；+1 Pod、requests/limits CPU +50m/+250m、
  memory +64Mi/+256Mi；临时存储计入 workspace 基线 128Mi/1Gi 再加 DAV
  64Mi/128Mi（显式 q.ScratchBytes 高于基线时采用 q.ScratchBytes），避免 DAV 配额
  把现有 workspace 容器本身锁死。无 exchange 时旧配额计算保持原样。
- admission：
  - workspace 侧要求 ready 的 claim 仅在 `/exchange` 读写、volume 名为
    `exchange`、pod 带 storage-id/generation 标签、UID 与 Home UID、GID 与
    Home GID 匹配；pending/revoked/错路径/错标签/无约束均拒绝。
  - `exchange` 缺省时保留旧工作区规则；显式存在时拒绝 workspace 读取 secret 卷。
  - DAV（`app=lab-exchange-dav`）只允许配置的受信发布身份、runtime 或已有可信 DAV
    Deployment 的控制器子对象；要求 namespace 注释 ready、名称
    `exchange-dav-<storage_id>`、storage-id/generation 标签、绑定 claim、`/data`
    读写挂载、单副本和现有安全规则。普通工作区伪造 DAV 标签会被拒绝。
  - exchange PVC 创建限定受信发布者/runtime；exchange PV 允许受信发布者/runtime
    或 `longhorn-system` 动态 provisioner，Longhorn PV 需 Retain/RWX/class/CSI
    handle。
- 控制器对 phase=revoked 列出 namespace 中的 Pod，若仍有工作负载引用该 claim，
  namespace 标记 `lab.example/exchange-mount-state=old-mount-present` 且
  `NamespaceStatus.Ready=false`/Message 提示停止或重建；无旧挂载/无法读取时分别标记
  blocked 状态。控制器不删除 PVC、不修改 Home/SSD/公共库，也不把“拒绝新请求”当作
  已卸载。
- `main.go` 增加受信 exchange 发布的 namespace/service-account 参数；默认空，只有
  显式配置的发布身份或 runtime 才能创建 W1/W4 交换资源（Longhorn PV 例外如上）。

## Terraform

- 新增 `enable_exchange`（默认 `false`）。只有 gate 返回
  `exchange_ready=true` 且 `enable_exchange=true` 时才挂载；claim 只能来自
  gate 的 `exchange_claim`（支持 `exchange_json` 回退），用户表单没有 claim/UID
  参数。动态 volume 是 PVC，挂载 `/exchange` 读写；没有 emptyDir 或本地目录回落。
- 工作负载带 `lab.example/storage-id` 和
  `lab.example/exchange-generation` 标签；precondition 校验 storage_id 32 位、claim
  派生和正 generation。pending/停用/无字段保持旧模板输出。
- 保留旧 Home、SSD、公共库、GPU、网络策略及测试行为。

## 验证命令与结果

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH
export GOPROXY=off GOTOOLCHAIN=local
git diff --check
(cd services/lab-runtime && go test ./internal/policy ./internal/desired ./internal/project ./internal/decision ./internal/admission ./internal/controller -run 'Exchange|R50|R31N' -count=1)
(cd deploy/coder-pilot/workspace && terraform fmt -check main.tf)
```

结果：`git diff --check` 通过；六个 Go 包全部通过（含 R50 新增 policy/desired/
project/controller/admission 测试）。`terraform fmt -check main.tf` 通过。

在临时副本（复制现有 `.terraform` 本地镜像、独立 TF_DATA_DIR）执行：

```sh
terraform init -backend=false -input=false
terraform validate
terraform test -filter=tests/r50_exchange.tftest.hcl
```

结果：`INIT=0 VALIDATE=0 TEST=0`，4 passed / 0 failed（ready 挂载与标签、pending
不挂载、默认关闭、错误 claim precondition）。另运行
`cd services/lab-runtime && go test ./... -count=1` 全通过。

## 模拟范围与未完成项

- 真实：Go 结构体 JSON 编解码/校验、fake Kubernetes HTTP/控制器状态、Terraform
  HCL 解析、plan 与 mock provider。
- 模拟：两名合成用户、合成 exchange PVC/PV/CSI、mock Policy/helper 与 Terraform
  provider；**未**连接真实 Longhorn、真实集群、真实 W1 观察、真实 W2 Policy、
  真实 W4 DAV、真实服务凭据、NAS、数据库或用户数据；未 apply 任何资源。
- W1/W2/W4 接口需固定版本联合验收：W2 应输出与样例同行的 desired/decision
  `exchange`，并让 `lab-policy-helper` 提供 `exchange_ready/claim/storage_id/
  generation`（或 `exchange_json`）；W4 应创建带约定标签的 DAV，并在通知其真实
  Pod 标签/凭据交接时确认 controller 的 namespace 注释；W1 应提供 PVC/PV 观察值及
  真实 UID/POSIX 证据。
- 仍需现场验证双节点调度、跨节点一致性、真实卷满/备份恢复、网络隔离、凭据轮换、
  workspace 停止后仍可访问、Nextcloud 刷新/撤权，以及旧挂载解除的 Coder 停止/
  重建操作。当前 controller 只标记阻断状态，**不能宣称已自动卸载**。
- 管理员/发布服务账号、WebDAV 服务账号的具体字段和实际集群凭据需统筹配置；本次
  默认发布身份为空，避免普通工作区或默认账号伪造 DAV/交换卷。

## 回退

撤销源码提交 `2f65e6db` 及本报告提交即可回到 R49 结束时；没有修改任何现有 PVC、
Home、SSD、公共库、论文或线上配置。`enable_exchange` 默认关闭，删除该变量使用即恢复
旧模板；如未来产生真实交换卷，回退时保留 PVC/数据，不删除卷，再按 W1/W2 的独立
回收审批处理。不要用旧 R49 NFS 生成器替代本 Longhorn/Policy 方案。
