# W1 第八轮生产者一致性报告

- 分支 `worker/w1-round8`，基线 `coordination-round8-review-v1`/pack review（`c4ae6f5` 产品）
- 未执行 root、集群写、server dry-run、真实库/NFS/配额/mount、导入/网关

## 1. 目标探针（中央 r8j-platform-probes，W1 部分 4/4）

```text
postgres-service-matches-idp-database-host   passed  postgres.lab-candidate-r8.svc.cluster.local
postgres-emission-consumes-validated-paths   passed  输入 dataPath/backupPath = 输出
home-executor-schema-positive                passed  lab_storage.config 接受
home-plan-only-emits-no-runtime-files        passed  exit 3，runtime_files=[]
```

实现：PG Service 统一 `postgres`（ns `lab-candidate-r8`，与 Keycloak `--db-url-host` 完全一致）；
`postgres.yaml` 由已验证 `databaseStorage`（PV 名/路径/容量/namespace）**生成**，不再复制固定模板；
路径默认 `/data/lab-candidate-r8/{postgres,postgres-backups}`；基础 PG 生成不依赖两用户 UUID。
plan-only（registry 未 READ 或 uid/project 为 null）只写 `plan.json`、exit 3，不留半包。

## 2. 输出与 W3 接口

`render_candidate.py --outdir` 生成：`plan.json`、`storage.json`、`executor.json`、
`acceptance.json`、`volumes.json`、`postgres.yaml`；前三者分别通过既有 storage/executor/
accept-nfs schema。`PROVENANCE.json` 记录命名空间、Service DNS、输出清单、W3 消费文件
（`postgres.yaml`/`plan.json`/`volumes.json`）、三库 DDL 位置、备份挂载路径、镜像未构建状态。

阻塞占位符明确列出，不声称可执行：`executor.device`、`runner.endpoint`、token 文件、
`kubeconfig`、`nfsExport.exportsFile`、真实 uid/project 注册表读回。README/acceptance 已统一
数据库名、完整命令与生成路径，删除未生成的 `/etc/lab-storage/executor.json` 与 `prepare ...` 简写。

## 3. 未执行/待联合

真实注册表读回、目录/配额/导出/PVC apply、三库初始化与私有恢复、镜像构建/导入、
W2/W3/W4 同 ref 合流。旧数据/备份/4320/已退役服务未触碰；Scratch 关闭。
