# W1 第八轮联合修订报告：库/存储产物与四个反例

- 分支 `worker/w1-round8`（沿用），基线 `coordination-round8-review-v1`（`1660936`）
- 未执行 root、集群写、server dry-run、NFS/配额/挂载、镜像导入、真实库/账号

## 1. render_candidate 边界与真实反例

实测中央 `r8f-readiness-probes.py` 的 W1 用例（在 review ref + 本轮文件的临时工作树运行）：

```text
home-valid-schema-fixture                        passed
home-output-consumable-by-existing-storage       passed (storage.config 接受)
home-awaiting-registry-not-executable            passed (registry_status=AWAITING 即使有数字也 exit 3)
home-database-pv-collision                       passed (reserved 加 candidate-pg-data → exit 1)
home-noncanonical-path                           passed (.. 路径 → exit 1)
home-unsafe-database-name                        passed (非法库名 → exit 1)
```

新增：registry_status 必须为 READ 才 executable；canonical 路径拒绝 `..`/`//`/末尾斜杠；
库名/role 严格 `[a-z][a-z0-9_]{0,62}`；冲突检查覆盖 **数据库 PV/路径** 与 Home PV/路径；
生成的可执行 `storageConfig` 通过既有 `storage.config`。

## 2. 实际 PostgreSQL 候选清单

`deploy/platform/new-pilot/postgres-candidate.yaml`：PG18.6 固定 digest StatefulSet/Service、
`candidate-pg-data`/`candidate-pg-backups` Retain PV/PVC（`/data/lab-platform-r8/{postgres,postgres-backups}`，
999:999、20Gi/50Gi）、Secret 引用 `candidate-postgres-auth`、非 root/只读根/资源限额；
三库/role 由 `render_candidate.py` 生成的 SQL（coder/policy/idp），role 密码只经 psql 变量，
DDL 中的标识符经过校验，不是未校验字符串。

## 3. 一次导出全部输入

```sh
python3 deploy/platform/new-pilot/render_candidate.py \
  --inputs deploy/platform/new-pilot/candidate.executable.example.json \
  --output /tmp/r8j/plan.json --outdir /tmp/r8j/out
```

生成并实测通过既有校验：`storage.json`（2 用户）、`executor.json`
（`lab_storage.config` 通过，root `/data/lab-storage-pilot-r8`）、`acceptance.json`
（uid 10000/10001）、`volumes.json`（每用户 Retain PV/PVC）、`postgres.yaml`、`plan.json`。
计划输入（null 身份/registry 未 READ）只出可审阅计划，不生成可执行文件。

## 4. 边界与未执行

示例身份是合成示范，不代表实际身份/文件系统已核验；真实 uid/project 仍需 root 读回注册表。
`acceptance.md` 已改为具体子命令与 `--max-write-mib 10241`（匹配 10 GiB 配额）；
Scratch 关闭；数据库只用新实例/新目录；旧库/旧 Pod/卷/注册表保留。
镜像构建/导入、真实库初始化、PVC/导出/配额现场写、W2/W3 同 ref 合流待联合验收。
