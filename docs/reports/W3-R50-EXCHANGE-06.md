# W3 R50 第六轮 · 完整准入与 webhook

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `fcd3fc78` |
| 源码提交 | `edf72fde` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-06.md` |

只改 `services/lab-runtime/`、`deploy/lab-runtime/r50-exchange-pilot/` 及本报告，
并新增 W1/W4 实际样例的本地测试副本；没有修改中央脚本、其他工作树、RBAC 线上对象或
真实凭据/用户数据。

## 修复内容

1. **bootstrap 与 DAV 身份**
   - W1 bootstrap Pod 读取 `lab.example/generation`；DAV 继续读取
     `lab.example/exchange-generation`，两者不再混用。
   - bootstrap 复核 W1 实际 PVC：`lab.example/owner-id`、`exchange-enabled=true`、
     两个 storage-id 注解和 generation；PV 复核 claimRef.name/namespace/UID，PVC
     `volumeName` 指向以 `pvc-*` 开头的动态 PV，CSI `driver.longhorn.io`、Retain、
     RWX、10Gi 及与初始化证据的 UID/handle 一致性。
   - DAV 未配置可信摘要镜像或镜像不是 `@sha256:<64 hex>` 时直接拒绝，不再跳过模板
     校验；bootstrap 同样要求可信摘要。
   - DAV 校验 Pod 绑定 UID/GID：容器未写 `runAsUser`/`runAsGroup` 时按 Kubernetes
     规则继承 Pod 安全上下文并核验绑定 UID；容器显式写入冲突 UID/GID 时拒绝。显式
     冗余且一致的值仍接受。保留非 root、fsGroup、只读根、allowPrivilegeEscalation、
     镜像、固定 args、三卷/Secret 和 security context 限制。

2. **W1 PVC/PV 生命周期**
   - CREATE PVC 校验 W1 的真实启用状态、两种 storage-id、owner 标签和当前 generation；
     命名空间 pending 但携带旧 PVC UID/handle 时拒绝（旧 PVC 同名重建保护）。
   - CREATE 动态 PV 要求精确 Longhorn CSI 身份、pvc-* 名、exchange-* claimRef、
     claimRef.uid 等于实际 PVC UID；读取实际 PVC 并复核其注解与代次，拒绝错卷或错
     claimRef。
   - UPDATE/DELETE 不再按调用者整体放行（旧代码会提前 return）：先根据 object 或
     oldObject 识别 exchange 卷并校验其身份；只有可信 PV 控制器（PV binder/GC）和
     配置的 Longhorn CSI 身份可执行必要的更新/回收。bootstrap 发布者/runtime 不再
     获得 PV 写权限；PVC 的删除也不再允许 bootstrap 发布者执行。
   - DELETE AdmissionReview 的 `object` 两种编码（JSON null、缺失）均使用
     `oldObject`；UPDate 若旧对象受管而新对象脱离受管 class/claim 则拒绝。普通 home
     与公共卷不匹配时保持旧放行行为。

3. **webhook CEL**
   - `webhook.yaml` 的 PV/PVC matchConditions 改为使用 `object != null` 与
     `oldObject != null`，`has()` 只作用于字段；CREATE、UPDATE、DELETE 都检查旧对象
     或新对象。保留 class/claimRef/name 精确匹配，home 不会被误选。
   - `object` 为 JSON null 或字段缺失时 Go 端均不会漏审。

4. **最小 RBAC**
   - 删除 bootstrap publisher 的通用 PVC DELETE；Pod DELETE 使用按人和 storage_id
     渲染的 `resourceNames`，仅限定 `exchange-bootstrap-<storage_id>`。不能删除用户
     工作区 Pod 或 home PVC。
   - 保留无 `persistentvolumes` 权限；README 明确 DAV 发布必须使用独立受控
     ServiceAccount/最小 Role（仅 `exchange-dav-<storage_id>` 的 Deployment/Secret
     生命周期），不得复用 bootstrap Role，也不得扩大全局 Pod DELETE webhook。

5. **测试**
   - 更新 W1/W4 实际提交样例副本（W1 `bootstrap-pod.example.json`、W4
     `fixture-nc-1/manifests/deployment.yaml` 转 JSON）到 admission testdata，逐字重放。
   - 新增缺挂载/错 subPath/重复/只读/init/本地替代旧负例仍保留；新增 DELETE
     null/缺失 object、W1 PVC 错误 generation/停用/缺 ID/错误 owner、PV claimRef
     UID 错配、bootstrap Pod 删除；新增 DAV 继承/冲突/未配置镜像测试及 bootstrap
     实际样例。

## 验收结果

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-runtime && go test ./... -count=1)
git diff --check fcd3fc78
bash /home/jay1an/coder/development/scripts/review/r50/pilot.sh
```

结果：`go test ./...` PASS；`git diff --check fcd3fc78` PASS；中央 `pilot.sh` PASS
（`TestR50Pilot` 全部子项，含实际 W1/W4 样例、WrongGeneration、Unconfigured）。
`kubectl create --dry-run=client --validate=false -f webhook.yaml` 仅作 YAML/客户端
解析通过，未做服务端 CEL 编译。

## 未测边界与对接

- 未连接真实集群、真实 CEL 编译、真实 webhook/RBAC 注册、Longhorn、NAS、W1
  初始化镜像、W2 Policy/helper、W4 实际运行或真实账号；未执行 apply、真实清理或
  运行中撤权。服务端 dry-run、真实 webhook 注册及最小权限绑定由统筹执行。
- W1 需提供 `lab.example/exchange-enabled=true`、两个 storage-id、owner 标签、
  `lab.example/generation`、实际 PVC/PV 及 claimRef.uid/CSI handle；bootstrap Pod
  使用 `lab.example/generation`。W4 需提供 DAV 镜像摘要、Pod generation 标签、
  `subPath=files`、`/data` 挂载、inherited Pod UID/GID 和 Secret 名称；W2 继续提供
  `exchange_ready/exchange_claim/exchange_storage_id/exchange_generation`。
- `reviewExchangeVolume` 与实际 W1 PVC/PV 的检查在 mock API 中验证；真实 Longhorn
  供应时 PV 的 claimRef.uid、动态 PV 名和 CSI handle 一致性仍需现场确认。
- 未声称旧挂载解除已完成；已有 PVC/Home/公共库不会因本轮删除。

## 回退

撤销源码提交 `edf72fde` 及本报告提交即可回到 `fcd3fc78`；默认关闭、没有修改任何
现有 PVC/Longhorn 卷、Home、公共库、用户文件或线上配置。若已创建真实交换卷，先停止
新发布/挂载并保留卷及 PVC，按 W1/W2 的受控清理流程处理后再回退。
