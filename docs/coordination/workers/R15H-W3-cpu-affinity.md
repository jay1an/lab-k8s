# 原 W3：CPU 模板仅余调度条件兼容，优先不改 Runtime 镜像

原工作树/分支继续，先合中央 `coordination-round15g-template-import-accepted-v1`。R15G 导入修订已合为 `a852fab`，统筹独立13项通过、候选官方真实导入也成功，**这些保持，不重做**。W1/W2/W4 已有任务与你并行，调度小修不等新镜像或型号授权；无Pod释放的后续观察接线等W2先交最小契约，不等其GPU功能完整交付。不新增 worker。

## 本次真实创建证据

- 受控模板 `68050cc3-94a0-4f31-95ba-8cefacb957fd`，版本 `d5cd57fe-e980-41a0-90db-9aa8a391668b`。
- 成员用正式 OIDC 自身会话创建 2 CPU / 4GiB / 0 GPU，helper 已正常读到实际 build 身份，Policy 实际完成授权、原子预留和可信 binding。
- Deployment 被运行中的 Go webhook 拒绝：`SECURITY_RULE: node-selector ... matchExpressions[1/2]: node affinity may not select the control plane`。原因是模板的 `control-plane/master DoesNotExist` 被 Go 静态规则不分 operator 拒绝。
- 统筹用同一实际 binding/预留做了两份真实 API server dry-run：原模板三个表达式仍拒绝；仅保留 hostname In 两台计算节点、同时仍保留 `nodeSelector lab.example/role=compute` 与 amd64 的版本成功。没有 apply 这份诊断变体，没有绕过准入。
- 脱敏证据（只读）：`/home/jay1an/coder/development/target/prepare-cpu-r15g/evidence/create-error.txt`、`affinity-current-template.txt`、`affinity-compute-hostnames-only.txt`。不要读该目录 private/真实凭据。

## 首选修法与验收

1. 首选在受控模板删除这两条重复的 control-plane/master 排除表达式，保留 compute role、amd64、两台已核验计算节点的 hostname 白名单、禁止 nodeName、无控制节点 toleration。不增加共享 Namespace、用户输入 image/claim、skip-admission 开关。
2. 若选择修 Go operator 语义而不是上述等效模板调整，先说明必要性与变更范围给统筹；它需要重建/导入 Runtime，当前优先走无需更新控制服务的模板修法。
3. 增加**生产者/消费者对应**的目标测试：实际模板规划出的 podSpec 通过现有 `StaticViolations` 安全检查，同时候选节点集合只含两台计算节点。不要只分别跑 mock Terraform 与无 affinity 的手造 Go fixture，再宣布两者兼容；可从 Terraform test/plan 的输出取实际 podSpec，再交同版 Runtime 验证，或给出等价可复现的本机检查入口。
4. 保留真实官方导入、13项目标模板检查、已有 stop/delete 带 state 流程；只跑受影响测试，不重跑旧认证/存储/SHA或大镜像构建。
5. 交模板源码小提交和 `docs/reports/W3-R15H.md`。统筹更新现有模板版本后继续合法 Pod/文件/停止释放/删除保文件的现场实验。不要自己发布或接触真实库、集群、root、NFS、预算、网关。

## 当前现场处置

失败试验通过官方 API stop succeeded、delete succeeded，GET workspace 已410；没有 Pod，临时 Service 已移除，Home保留。CPU pool 已由统筹暂时关闭并附中文原因，避免用户重复失败；GPU未开放。**现有ExpireReservations并不按 expires_at 直接清理无Pod实例；超过10分钟后仍预留2CPU/4GiB/1workspace。** 统筹没有伪造UID或SQL强改账本。W2按 `R15H-W2-never-created-release.md` 先交可信无对象释放契约；你再增加从未有Pod实例的完整工作负载/Pod LIST证据，不能继续在 prev.UID为空时永远跳过，也不能用猜的Pod UID/单次空列表释放。先独立交调度小修，再接该小契约，正常活Pod/名单失败保护保持。
