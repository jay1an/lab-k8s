# W5 R35 GPU 独立验收

2026-12-03，新加坡时间。中央基线 **`33ee58a`**；W2 **`13e8f8b`**（文档 `33e3880`）；
W3 准入修订 **`ef074cb` + `36cf93f`**。隔离 PostgreSQL、W3 模板/ Runtime 测试；未真实
集群/CUDA/模板发布，现场与 CUDA 由统筹执行。

## 版本与证据

- 现场证据：`/home/jay1an/coder/development/target/prepare-gpu-pilot-r35e/evidence/`
  - `pilot-portal-running.json`：单节点 allocated.gpu_cards=1
  - `pilot-ledger-running.json` / `pilot-ledger-stopped.json`：usage GPUs 1/0
  - `pilot-pod-resources.json`：1 CPU / 2GiB / nvidia.com/gpu 1
  - `pilot-runtimeclass-temporary.json`、`pilot-cuda.json` 等
- 逐卡归属只按 Pod/容器 GPU request + reservation/ledger 记录；节点 `allocated.gpu_cards`
  只能证明节点总量，不能单独证明某张卡归属。

## 1. 额度扣减（实际 Policy 逻辑）

```bash
cd services/lab-policy
LAB_POLICY_TEST_DSN=... go test -count=1 -run TestR35E ./internal/store/
# PASS TestR35EManagedGPUCardIsSubtractedOnce
go test -overlay=... -run TestW5R35EReservedWithoutPodPlusExternal ./internal/store/
# PASS
go test -overlay=... -run TestW5R35ERepeatedObservationReleasesOnce ./internal/store/
# PASS
```

实际结果：

| 场景 | 结果 |
| --- | --- |
| 4 卡，受管 running Pod + COMMITTED 预留各 1（同一张） | allocated=1、active=1、external=0 → **available=3** |
| 未创建 Pod 的 RESERVED 预留 1 + 外部 Pod 1 | **available=2** |
| 停止/确认释放、节点 allocated=0 | **available=4** |
| 重复 missing observation / 重复 ExpireReservations | 第一次 releases=1，第二次 releases=0；容量保持 4 |

现场 running 证据中 `pilot-verified-capacity-running.json` 记录 total=4、available=2，node
allocated=1、ledger GPU usage=1。这两个读数仅证明节点分配总数与 Policy 账本用量，无法确认存在另一张外部卡。停止后 ledger GPUs=0，试验模板和节点临时标签已清理。

## 2. 工作区准入

W3 模板实际渲染测试：

```bash
cd deploy/candidate-artifacts/r35-gpu-template
/home/jay1an/coder/toolchain/bin/terraform test -filter=tests/owner_guard.tftest.hcl
# 5 passed: import / pilot / other owner / wrong type / zero GPU
```

渲染断言包括：批准 pilot 的 deployment 使用 `lab-nvidia-workspace`、`gpu_count=1`、
`gpu_type_id=tesla-t4-16gb`；零卡 deployment 的 RuntimeClass 为 null 且不创建 GPU binding。

Runtime 准入实际处理：

```bash
cd services/lab-runtime
go test ./internal/admission ./internal/controller   # PASS
go test -overlay=... -run TestW5R35EPoolModelTolerationAndCPU ./internal/admission/  # PASS
```

- 正确池 `gpu-standard`、型号 `Tesla-T4`/`tesla-t4-16gb`、`lab-nvidia-workspace` 的单 T4
  Pod 通过；
- 错池 `gpu-premium` → 拒绝；
- 错型号 `A100` → 拒绝；
- `Exists` 宽泛容忍 → 拒绝；
- 零卡 CPU Pod 使用原 CPU 路径通过。
- 兼容旧 `nvidia` RuntimeClass 名称，但该 RuntimeClass 注入的 Exists toleration 仍拒绝。

## 3. 失败预留回收

W3 现有测试：

```text
TestCompletedVerifiedHomeInitDoesNotBlockNeverCreatedRelease PASS
TestUnknownObjectStillBlocksNeverCreatedRelease             PASS
TestTwoLivePodsThenBothMissingRelease                       PASS
TestUpgradeRecoversMissingPodFromPolicyAndReleasesOnce      PASS
```

W5 独立补测 `w5-r35e-controller_test.go`：

- 已完成、镜像/owner/claim/PVC/UID/GID 可核验的个人盘初始化 Pod → 不阻止回收；
- 仍在运行的初始化 Pod（Succeeded 改为 Running）→ never-created release 0；
- Pod LIST 不完整 → Reconcile 报错，never-created release 0；未知/不可归属对象也阻止；
- Coder 停止/删除后，已有 release-once 用例确认同一预留只释放一次。

## 剩余阻塞

- 真实模板发布、Coder 工作区创建、GPU 调度、CUDA 实测由统筹；本轮未部署。
- 现场证据的逐卡归属仍需 Pod UID/节点卡 UUID 的单独关联；`allocated.gpu_cards` 仅是节点
  总量，不能替代该关联。
- 回环/隔离模板测试使用 fixture helper，非现场真实 helper；现场发布前需重采实际 build。

## 结论

W2 `13e8f8b` 的受管卡去重与 W3 `ef074cb`/`36cf93f` 的池/型号/RuntimeClass 准入通过隔离
验收：受管 1 卡只扣 1（available=3），RESERVED+external 为 2，停止后恢复 4 且重复观测只
释放一次；错池/错型号/宽泛容忍拒绝，零卡 CPU 路径保留；失败/运行中初始化 Pod 与不完整
扫描不会提前回收。可交统筹做现场发布与 CUDA 复测。

## 统筹复核

原有对照及新 RuntimeClass 准入通过。补充负例发现两处发布阻塞：已提交预留的 Pod 缺失时，外部 Pod 的一张卡被当成重叠而扣除，可用卡实测 3、预期 2；成功 Pod 即使 PVC UID 不匹配或缺少 Home 挂载，Runtime 仍发出预留释放请求。这两项均在隔离测试复现。证据见 `target/review-r35-followup/`，本轮未发布候选。
