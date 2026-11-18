# W3 R15F-A：Webhook UPDATE 的调度器语义

状态（2026-11-18）：**本机修复完成，可先推进 CPU；未接真实集群。**

| 项目 | 值 |
| --- | --- |
| 分支/工作树 | `worker/w3-round6-joint` |
| 合流 | `1967cf7`（merge `coordination-round15-review-v1`） |
| 改动 | `services/lab-runtime/internal/admission/handler.go`、新增 `update_scope_test.go`；保留中央 QA `coordinator_r15_update_test.go` |
| 报告 | 本文件 |

## 1. 问题

CEL 已允许 UPDATE 保持原 nodeName，但 Go `StaticViolations` 对任何非空 `spec.nodeName`
一律拒绝，导致已调度 Pod 的合法元数据更新被 webhook 拒绝，与 VAP 矛盾。

## 2. 修复（只放开合法的调度器结果）

`staticViolationsForRequest` 在两次静态检查（cheap 与 backend constraints 之后）中，
仅当以下全部成立时过滤掉 `RuleNodeName/spec.nodeName`：

- `operation == UPDATE` 且存在 `oldObject`；
- 新旧对象 `spec.nodeName` **非空且相同**；
- 新旧对象的可信 `lab.example/owner-id` 与 `lab.example/workspace-id` 都等于本次审阅的
  owner/workspace（伪造旧对象不能解锁）。

其余情况保持不变：CREATE 指定 node → 拒绝；UPDATE 换 node → 拒绝；无 nodeName → 通过。
没有清空规则、没有对所有 UPDATE 放过。

## 3. 验证

```text
TestCoordinatorR15ScheduledPodMetadataUpdate
  create before scheduling                  PASS
  create cannot pin node                    PASS
  update preserves scheduler placement      PASS
  update cannot move node                   PASS
TestUpdateScopeForgedOldObjectCannotUnlockNodeName  PASS
go test ./internal/admission/ -count=1              ok（含既有 create/security 测试）
```

## 4. 未执行

未连真实 API server；真实 webhook/Pod 更新仍待统筹重建单个 Runtime 镜像后验证。
GPU/catalog 的后续修正在 `W3-R15F.md` 另报。
