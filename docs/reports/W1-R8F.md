# W1 第八轮修订报告：可渲染的新库/Home 输入

- 分支 `worker/w1-round8`，基线 `coordination-round8-review-v1`（`1660936`）
- 未执行 root、集群写、server dry-run、NFS/配额/挂载、镜像导入、真实库/账号、网关

## 1. 可离线渲染的候选输入

`deploy/platform/new-pilot/candidate.inputs.json` + `render_candidate.py` 从一个显式 spec 生成：

- 两用户 namespace `coder-u-<完整 UUID>`、claim `home-<uuid32>`、volume
  `lab-home-<uuid32>`、容量/Retain/挂载点；
- coder/policy/idp 三库各自 role/DB DDL 与 Retain 卷约束；
- 与保留路径/PV 的冲突检查（`/data/lab-storage-*`、`/data/lab-platform` 与既有 PV）；
- `executable` 标志：uid/project_id 为 null 时仍输出可审阅计划（exit 3），标记
  `PLAN_ONLY_AWAITING_REGISTRY` 并给出 blocked reason；补齐后 exit 0 并输出
  `storageConfig`（可直接交给既有 `portal-storage.py` v1 schema）。

实测：

```sh
render_candidate.py --inputs candidate.inputs.json --output /tmp/r8f-plan.json
# exit 3, executable=false, homes=2, conflicts clear
render_candidate.py --inputs candidate.executable.example.json --output /tmp/r8f-exec.json
# exit 0, executable=true, 2 users (uid 10000/10001, project 100000/100001)
```

## 2. 给 W2/W3 的消费文件

- W2 提供两个真实 Coder UUID；`candidate.executable.example.json` 展示补齐身份后的最终形态。
- W3 消费 `plan.json` 的每用户 `namespace/claim/volume/capacity` 与数据库 names/Retain；
  PV/PVC 均 Retain、不假设 StorageClass；模板 UUID 未产生前即可准备 Home。

## 3. 验收与边界

`deploy/platform/new-pilot/acceptance.md` 已改为具体子命令/参数：host-preflight →
preflight(plan) → prepare(operator `--execute`) → nfs_export plan/apply/verify →
accept-nfs write/verify（`--max-write-mib 10241`，与 10 GiB 配额匹配，不用默认 128Mi
冒充 EDQUOT）→ `db-verify --fingerprint`。数据库只用新实例/新目录；PG16 仅测试边界；
Scratch 关闭；回滚保留新旧 Home/PVC/注册表/数据库，只停新服务/新导出片段。

## 4. 未执行/待联合

注册表 root 读回与 uid/project 填写、目录/配额/导出/PVC apply、真实库初始化/恢复、
镜像构建/导入、W2/W3 同 ref 合流；旧包/镜像/数据保留。
