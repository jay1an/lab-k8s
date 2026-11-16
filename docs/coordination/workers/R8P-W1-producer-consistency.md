# 原 W1：只修数据库/存储实际输出一致性

你是 W1，无需此前上下文。沿用 `/home/jay1an/coder/worktrees/w1-platform-storage` 与
worker/w1-round8；先读中央 development 下 ROUND8-PACK-FIXES.md、COORDINATOR-R8J.md。
中央定位 coordination-round8-pack-review-v1，产品 c4ae6f5。你上次的四个输入反例已经
通过；executor schema 也通过，不重做旧功能。实现目录仍为 deploy/platform/、
deploy/candidate-artifacts/、必要 scripts/storage/，不要改 W2/W3/W4。

本次必须完成：

1. PG Service 改为共同 `postgres`，Namespace lab-candidate-r8，与 W2 DNS 精确一致；
   Namespace、Retain PV/PVC、独立三库/角色、Secret refs 可实际生成。基础 PG 生成不依赖
   尚未产生的两用户 UUID/UID。路径用 `/data/lab-candidate-r8/...`；渲染必须消费已验证
   databaseStorage 输入，而不是读固定 postgres-candidate.yaml 原样复制。改变 dataPath/
   backupPath/PV/namespace 后最终输出要一致，冲突仍拒绝。
2. `--outdir` + 未知 UID/project 的 PLAN_ONLY 不能抛异常/先写 storage.json。只输出明确
   plan、exit 3；不生成 executor/storage/acceptance/volumes 等运行文件，失败不留半包。
   已知真实注册值时这些输出仍被现有 storage/executor/accept-nfs 校验器接受。
3. 把 README/acceptance.md 的数据库名、完整生成命令、生成/消费路径统一，删掉未生成
   的 /etc/lab-storage/executor.json 与 prepare ... 用法。device、runner endpoint、token
   文件等真实执行输入不能用 /dev/sda1、lab-api.invalid 占位还称可执行；未知项列 blocked。
   保持新目录/新导出，不能覆盖旧注册表/旧系统配置。
4. 给 W3 明确同一生成输出目录中的 postgres.yaml、plan.json、volumes.json 与 provenance
   清单；三库初始化 DDL、私有输入/备份挂载/恢复验证的准确联合步骤完整可审阅。镜像未构建
   如实 blocked，等最后共同 ref 再打包，不重复已有 Go/前端构建，不伪造 digest。

复现：中央 scripts/review/r8j-platform-probes.py 的 postgres 两项和 plan-only 项，证据
target/review-round8j/platform-66c654f7/review.json；另保留上一轮输入拒绝正反例。
本轮只交 W1-R8P.md 与实现提交，写真实输出路径和对 W3 的接口，不把别人的失败算自己通过。
不运行 root/sudo、集群写/server dry-run、真实库/NFS/配额/mount/chown、导入/网关变更；
不得碰当前4320、旧数据、备份与已退役服务。完成后由用户通知统筹，不自动发其他会话消息。
