# R27 更新启动冲突：已按原规格恢复，Jupyter端到端通过

2026-11-29，新加坡时间。用户在停止、更新模板、启动过程中报告helper CONFLICT。
这次明确的失败启动意图与普通worker/导入OK不同；统筹仅恢复该失败尝试，没有停止任何运行实例。

## 原因与时间线（已实测）

工作区blush-mollusk-13/bed3deb4-e618-4b2b-86f4-5e4022e4d9aa：

- 00:32:30：旧793165ff stop job succeeded，Kubernetes中旧工作负载已不存在。
- 00:32:36：用户开始c2e8547b新版本start，旧reservation仍持有额度，安全准入拒绝。
- 00:33:40：后台自动将旧4d8c897b…reservation标为RELEASED，约比stop完成晚70秒。

因此是Coder停止完成与Policy异步回收之间的短暂窗口，不是NAS/Jupyter损坏或永久卡账。
只读SQL事务及正常API证明上述状态；没有UPDATE/DELETE/强制清零账本。
另有旧3aaf7f16…释放409日志，未操作，未将其认作本案主因。

## 恢复与验证

再次确认最新是原失败3974016f build、没有工作负载、没有RESERVED/COMMITTED旧占用后，
通过r22a正常HTTPS会话只重试一次start，参数完全保持：2CPU/4Gi、GPU0、host auto、
cpu-dev-diagnostics-r26，模板c2e8547b。

新build **360c4bff-ec09-40a2-9d0c-c8a44160240b** 已succeeded，Pod
coder-bed3deb4-e618-4b2b-86f4-5e4022e4d9aa-bbc6c8cf8-48vpn在t4-02 Running/Ready；
Agent connected，Jupyter与code-server均healthy。通过真实Coder HTTPS认证访问
Jupyter app的/api/status及/lab均200，HTML确有JupyterLab，门户连接接口Jupyter ready。
这次补齐了真实工作区端到端验证，未创建笔记本/执行用户代码或修改用户文件。

账本当前新reservation COMMITTED 2CPU/4Gi，旧row RELEASED，没有重复持有；20份PVC UID/spec
及B ivory原Pod/Running保持。个人盘READY，未直接清理或迁移数据。会话测试结束正常退出。

## 后续仅原W2小修

helper对精确previous_instance_still_live冲突做约90秒有界、可取消等待，防止用户正常快速
停止/启动时只能手动重试；仍经原admit安全检查，不放松旧实例存活保护。提示词
workers/R28-W2-release-wait.md已准备，其他worker暂无新任务，不自动发消息/新增worker。
当前现场恢复不等该产品修订，禁止为测试它再启停正在运行的blush。

证据target/review-r27-conflict/{coder-workspaces,policy-ledger,retry-created,retry-running,
jupyter-live,ledger-after-retry}.json。SQL/日志仅私有保存，凭据未输出/入Git。
