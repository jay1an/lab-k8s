# W3 R50 第五轮 · 交换卷全生命周期准入

源码提交：`21648e19`。起点 `967092ef`。仅改 `services/lab-runtime/`、`deploy/lab-runtime/r50-exchange-pilot/` 与本报告；未改中央脚本、其他工作树、集群、NAS、真实数据库或凭据。

## 复跑命令与结果

```bash
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-runtime && go test ./... -count=1)
# cmd/lab-runtime、internal/admission、controller、desired、expiry、
# homebackup、kube、leader、longhorn、policy、project 全部 ok
git diff --check 967092ef
# 无输出，退出 0
```

`go test ./...` 未使用真实 PostgreSQL、集群、NAS 或凭据；admission 测试使用 fake Policy provider 与本地 httptest Kubernetes API。`deploy/lab-runtime/r50-exchange-pilot/*.yaml` 已用本地 PyYAML 解析通过，但未 apply。

## 修改

### 1. PVC/PV 精确识别与动态 PV

- 不再只按 `exchange-` 名称前缀；PVC 以专用 StorageClass `lab-exchange-longhorn`/精确 `exchange-<32hex>` 名称识别，PV 以专用类、`claimRef.name=exchange-<32hex>`、`claimRef.namespace`、动态 `pvc-*` 名称和 Coder namespace 身份识别。
- 动态 PV 名称 `pvc-<uuid>` 不再跳过；核对容量 10Gi、RWX、`Retain`、Longhorn CSI、`volumeHandle` 的 `pvc-*` 句柄、claimRef 与 namespace 的 pending storage/claim。
- PV `CREATE` 只允许精确的 Longhorn CSI 身份（默认 `system:serviceaccount:longhorn-system:longhorn-csi-service-account`，可通过配置覆盖）；不再信任整个 `longhorn-system` 前缀。
- `UPDATE`/`DELETE` 覆盖合法控制器更新与回收：仅精确 Longhorn provisioner 和 Kubernetes PV binder/Garbage Collector 等受控身份可执行；发布者没有任意 PV 写权限。
- 普通 home/public PV（非 exchange 类）原样放行；`reviewExchangeVolume` 对非 exchange 对象返回不改动。

### 2. W1 bootstrap 独立受控路径

- 新增 `reviewExchangeBootstrap`，默认拒绝，仅允许配置的交换发布者或 runtime 身份创建 `lab-exchange-bootstrap` Pod。
- 校验真实 `PVC`/`PV`（不仅凭标签）：PVC Bound、专用类、RWX、10Gi、Owner 标签、UID、PV claimRef/namespace、Retain/Longhorn CSI/`pvc-*` 句柄，且 namespace binding 必须 pending。
- 校验 Pod 名称、`app`/storage/generation/owner 标签、单容器、固定配置镜像（`ExchangeBootstrapImage`）、无 command 覆盖、完整 8 个 args 顺序（UID、GID、storage_id、claim、coder_uuid、pvc_uid、volume_handle、generation）、仅 `bootstrap` PVC 挂 `/bootstrap`、非 root UID/GID、资源 requests/limits、禁用 token/service links、非 host 网络、RestartPolicy Never、compute nodeSelector。
- 新增受控 Pod 删除路径：bootstrap/DAV Pod 仅交换发布者/控制器可删除；普通 Pod 删除仍保持原有 fail-closed 处理。现有 scheduler-only `pods/binding` 规则保留。

### 3. DAV 完整链路

- 保留既有 DAV 发布者、ready 代次、唯一 PVC、`/data` subPath=files 检查；新增独立配置 `ExchangeDAVImage` 时核对：
  - 单容器、镜像摘要、无 command、固定 W4 args、真实 `volumeHandle`/`pvc_uid` 证据；
  - 仅此人的 `exchange-dav-auth-<storage_id>` / `exchange-dav-tls-<storage_id>` 只读 Secret 挂载，拒绝额外卷或 Secret；
  - UID/GID/非 root/只读根/禁止提权、无 service-account token、无 host 网络、compute nodeSelector；
  - Deployment 单副本 + Recreate；继续校验 ReplicaSet/Deployment owner 链。
- 当前配置为空时保持既有单元测试夹具的兼容路径；生产必须显式配置两个镜像。

### 4. 配置与部署候选

- `admission.Handler` 新增：`ExchangeBootstrapImage`、`ExchangeDAVImage`、`ExchangeProvisionerNamespace`、`ExchangeProvisionerServiceAccount`。
- `cmd/lab-runtime` 新增 flags/env：
  - `LAB_EXCHANGE_BOOTSTRAP_IMAGE`
  - `LAB_EXCHANGE_DAV_IMAGE`
  - `LAB_EXCHANGE_PROVISIONER_NAMESPACE`
  - `LAB_EXCHANGE_PROVISIONER_SERVICE_ACCOUNT`
- 新增默认禁用候选（未加入 `kustomization.yaml`）：
  - `deploy/lab-runtime/r50-exchange-pilot/webhook.yaml`：cluster-scoped PV webhook **不使用 namespaceSelector**，用 matchConditions 限定 exchange 类/claimRef/名称；PVC webhook 使用 managed namespaceSelector。
  - `deploy/lab-runtime/r50-exchange-pilot/rbac.yaml`：发布者仅有用户命名空间的 PVC/Pod 最小生命周期权限，无 persistentvolumes 写、无 binding 权限。
  - `deploy/lab-runtime/r50-exchange-pilot/README.md`。

## 与中央测试的同步参数

`scripts/review/r50/combined.go.txt` 当前直接调用 `reviewExchangeDAV` 的 Handler 只设置了 publisher 身份。启用本轮完整 DAV 模板检查时，中央测试需补充：

- `ExchangeDAVImage` 设为合成测试镜像 `lab.local/lab-exchange-dav@sha256:` + 64 个 `b`（或实际发布摘要）；
- 对应 W4 Deployment 的容器镜像改为同一摘要，并带上真实 `--expected-source`/args、auth/tls Secret 挂载；
- 若要覆盖 bootstrap，设置 `ExchangeBootstrapImage` 为 `lab.local/lab-exchange-bootstrap@sha256:` + 64 个 `a`，并让测试 Pod 使用真实 PVC/PV 对象；
- `ExchangeProvisionerNamespace`/`ExchangeProvisionerServiceAccount` 可指定测试 Longhorn 身份，默认仍只精确信任 `longhorn-system`/`longhorn-csi-service-account`。

未修改中央 `combined.go.txt`；留待统筹同步。合成摘要只用于离线测试，不能用于真实部署。

## 测试新增

- `TestR50ExchangeDynamicPVAndControllerUpdate`：动态 PV 创建、精确 Longhorn 身份拒绝其他账号、PV binder 更新、普通 home PV 放行。
- `TestR50ExchangeBootstrapFullHandler`：经完整 `Handler.Review` 的 bootstrap Pod 准入、command 覆盖拒绝、scheduler binding 通过。
- `TestR50DAVFullTemplateAndImageChecks`：完整 W4 DAV 模板、错误镜像/command 拒绝。
- 原有 DAV/claim 测试保留并补充 10Gi 夹具与 namespace exchange 注解。

## 真实与模拟边界

- 所有测试为离线随机 UUID、fake Policy provider、本地 httptest Kubernetes API；未运行真实 W3 Controller、W1 bootstrap 进程、W4 Nextcloud/DAV、真实 Longhorn CSI/PV、集群 webhook TLS 或 RBAC apply。
- 未验证真实调度器 binding 事件、真实初始化 Pod 删除/重建、配额在真实集群的先后占用、实际卷挂载和网络策略。
- 候选 webhook/RBAC 未 apply、未加入 kustomization，未对真实集群产生影响。

## 回退

- 本轮候选 webhook/RBAC 独立目录，默认未启用；移除该目录引用或停止 apply 即可回退。
- 将 `LAB_EXCHANGE_*` 配置置空或删除对应 flags 可回退到旧配置：DAV 完整模板检查在镜像为空时不启用；bootstrap 路径在镜像为空时默认拒绝，不产生新授权。
- 源码提交 `21648e19` 为可单独回退的本地提交；不删除 PVC/PV/Longhorn 卷、home、个人盘或任何现有数据。
