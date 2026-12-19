# W3 R50 第二轮 · 实际挂载与准入

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `844899b3` |
| 源码提交 | `622574be` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-02.md` |

仅修改 `services/lab-runtime/internal/admission`、`services/lab-runtime/internal/controller`
及对应 R50 测试，另写本报告；未重新同步整棵树或修改其他工作树、中央脚本、线上服务。

## 修复

- workspace 的 `exchangeViolations` 现在要求声明的 exchange 卷必须恰好在**普通主容器**中
  挂载一次：路径 `/exchange`、读写；拒绝卷已声明但没有挂载、仅 init/ephemeral 挂载、
  重复挂载、错路径和只读挂载。仍保留 storage-id/generation 标签、Home UID/GID、
  pending/revoked 和 secret 卷拒绝。
- DAV 的 `reviewExchangeDAV` 同样要求声明的 owner claim 恰好一次主容器挂载在 `/data`
  （读写）；拒绝没有挂载、仅 init/ephemeral、重复、错路径和只读；并继续校验受信发布
  身份、名称 `exchange-dav-<storage_id>`、namespace 的 ready 绑定和 generation 标签。
- 控制器 ready 校验按 W1 PVC 对齐：
  - 要求 `lab.example/owner-id` 标签和 `lab.example/exchange-storage-id` 注解匹配；
  - 校验 PVC namespace/UID/Bound、storage class `lab-exchange-longhorn`、RWX、
    10 GiB、PV 名以动态 `pvc-*` 开头；
  - 校验 PV claimRef 的 namespace/name/UID、Retain、RWX/class/capacity、
    `driver.longhorn.io` 与真实 `volumeHandle`。
- W1 PVC 创建仍只允许受信 exchange 发布身份或 runtime；Longhorn 动态 PV 的
  `longhorn-system` provisioner 作为存储子系统例外，但仍校验其 class/RWX/Retain/
  CSI handle。普通 workspace 不能创建/改写 exchange 卷或 DAV。
- 保留上一轮的 pending 配额、ready 挂载、revoked 阻断状态、旧用户/Home/SSD/公共库回归。
- Terraform 仍为默认关闭 `enable_exchange`；W2 的四个扁平字段
  `exchange_ready`、`exchange_claim`、`exchange_storage_id`、`exchange_generation`
  继续由 gate 读取（并兼容 `exchange_json`）。

## 测试

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH
export GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-runtime && go test ./internal/admission ./internal/project ./internal/controller -run 'Exchange|R50' -count=1)
(cd deploy/coder-pilot/workspace && terraform fmt -check main.tf)
bash /home/jay1an/coder/development/scripts/review/r50/combine.sh TestR50CombinedNoMount
git diff --check 844899b3 HEAD
```

结果：

```text
admission PASS
project PASS
controller PASS
terraform fmt -check main.tf PASS
TestR50CombinedNoMount PASS
git diff --check 844899b3 HEAD PASS
```

临时副本使用本地 provider 镜像/独立 `TF_DATA_DIR` 的 `terraform init -backend=false`、
`terraform validate`、`terraform test -filter=tests/r50_exchange.tftest.hcl`：
`INIT=0 VALIDATE=0 TEST=0`，4 passed / 0 failed。此前完整 `go test ./...` 通过。

## Webhook 与 RBAC 实际覆盖

- `deploy/lab-runtime/webhook.yaml` 的实际 workload 规则覆盖
  `pods`、`deployments`、`replicasets`、`statefulsets`、`daemonsets`、`jobs`；
  `reviewExchangeDAV` 的 Deployment/Pod 路径在覆盖范围内，但 `PersistentVolumeClaim`
  和 `PersistentVolume` **不在当前 ValidatingWebhookConfiguration 的 resources 列表中**。
  因此本轮实现了 PVC/PV 的 admission 代码，实际集群仍需统筹把 PVC/PV 规则加入
  对应 webhook/bundle 后才生效；不能声称 W1 资源已由现有 webhook 实际拦截。
- `deploy/lab-runtime/rbac.yaml` 已允许 runtime 读取 PVC/PV 及创建/更新部分对象，
  但 W1/W4 发布身份、`exchange-publisher` 配置和实际 ServiceAccount 不在本轮允许改动
  的部署文件中；未配置时默认拒绝交换卷/DAV 发布。实际部署需由统筹配置发布身份。
- W4 的 DAV 清单仍需带 `lab.example/exchange-generation` Pod 标签；本轮保持严格标签
  检查，没有放宽。W2 helper 的四个 exchange 字符串字段已是模板依赖，未接入 helper
  前不能实际挂载。

## 未验证范围

- 未连接真实集群、Longhorn、NAS、真实 W1 观察、真实 W2 Policy/helper 或真实 W4 DAV；
  未执行真实 apply、Webhook 注册、RBAC 生效、DAV 运行或凭据轮换。
- 未验证真实 PVC/PV 的 Longhorn 动态绑定和双节点调度；没有真实数据/用户。
- 旧挂载解除仍只通过 controller 的 Pod 列表/标记和阻断状态表达，未执行 Coder
  停止/重建；不能宣称默认已卸载。实际 PVC 保留。

## 对接产物与回退

- W1：PVC 必须有 `lab.example/owner-id`、`lab.example/exchange-storage-id` 注解，
  动态 PV 名为 `pvc-*`；调用中央组合测试。
- W2：按四个字符串字段输出 helper（或 `exchange_json`）；其真实 Policy 输出需固定版本
  联调。
- W4：提供受信发布身份、带 storage/generation 标签和 `/data` 主容器挂载的 DAV。
- 回退只撤销 `622574be` 和本报告提交；第一轮 R50 代码和默认关闭的 `enable_exchange`
  保留。没有修改或删除现有 PVC、Home、SSD、公共库、论文或线上服务。
