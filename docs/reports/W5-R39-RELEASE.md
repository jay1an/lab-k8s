# W5 R39 Release：双卡正式候选隔离验收

2026-12-07。固定中央提交 **`0ef48c8`**（当前 `35ca585` 文档）。W2 配额修订、W3 正式
`lab-gpu-t4` release profile 已合入；隔离 PostgreSQL、实际 Policy、Terraform 缓存；未真实
Coder 导入/GPU/现场发布。

## 1. Runtime 配额

```bash
cd services/lab-policy
LAB_POLICY_TEST_DSN=... go test -count=1 \
  -run "TestR39RuntimeQuotaUsesBudgetNotTierGrant|TestDecideAndDesiredStateOverHTTP|TestR39MultiCard" \
  ./internal/store/ ./internal/httpapi/
# PASS
```

实际断言：

- 账号硬上限 GPU=4、等级授权=3 时，`DesiredStateSnapshot` 的
  `Quota.GPUStandard=4`、`GPUTotal=4`，不叠加 tier grant 成 7；
- 2+1 两个工作区可用，第四张按等级/预算拒绝；
- 停止回收后 usage 归零；
- 标准/高级分别计数；旧型号 Grant 保持原预算/型号语义。

## 2. 正式 release profile/归档

```bash
# 实际归档
P=target/review-r39-coordinator/r39-release-tf.m4tB5T/.../lab-gpu-t4-release.tar.gz
tar tzf "$P"   # 含 ./、main.tf、profiles、release/、cluster/ 等目录条目
```

- profile：`available_gpu_count=2`、`gpu_pool=gpu-standard`、
  `approved_gpu_type_ids=["tesla-t4-16gb"]`、`lab-nvidia-workspace`；
- 正式 slug 复用 `lab-gpu-t4`，`gpu_count` 选项 0/1/2，`max_gpu_cards=2`；
- 环境登记/回退快照 `r39-release-rollback-readback.json`：当前单卡基线
  `max_gpu_cards=1`、active version `1e23c016-…`、published env `gpu-t4-pytorch`。

Terraform 目标测试（缓存/离线配置）：

```text
lab_gpu_release.tftest.hcl   3 passed: approved 1 / approved 2 / CPU
lab_gpu_multi.tftest.hcl     4 passed: 1 card / 2 cards same node / 3 rejected / stop
sh tests/test_release_negatives.sh
  negative_budget / incomplete / no_grant / server_reject
  均按预期原因拒绝
```

## 3. 边界/未执行

- 未用官方 Coder 导入正式归档、未发布/切换默认版本；实际 W3 GPU 模板未在 Coder 创建
  工作区。
- 未部署 Runtime/Kubernetes 目标、未跑真实双卡 GPU/NCCL；Coder 合成工作负载证据仅作
  上轮启停参考，不算正式 GPU 验收。
- 现场当前仍单卡；默认版本切换由统筹执行。

## 结论

固定 `0ef48c8` 的 Runtime 配额投影 4（4+3 不叠加）、2+1/第四张拒绝/停止归零、正式
release profile 归档、1/2 卡与 CPU 测试、四类负例拒绝均通过隔离验收。正式 Coder 导入、
Kubernetes 落点和实机双卡仍待现场联合验收。
