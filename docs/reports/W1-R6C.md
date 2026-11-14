# W1 第六轮收尾报告：官方 schema 核验与 PV 引用

- 分支 `worker/w1-round6-closeout`，基线 `coordination-round6-closeout-v1`（`b5912e4`）
- 提交 `81a5898`（本报告提交在其后）
- 未执行 root、集群写、真实 PG18.6 恢复、宿主 socket、数据删除

## 1. DB 恢复比较器（真实官方 schema）

`deploy/platform/postgres/db-verify.py --fingerprint` 重写：

- 必需表/列：users(id,username,hashed_password,status)、workspaces(id,owner_id,template_id,name)、
  templates、template_versions、workspace_builds、files(id,hash,data)。
- 缺表或缺列**直接失败**；不再静默跳过未知列。
- 每列按类型生成强摘要（bytea 用 `encode(hex)`，其余 `::text`，NULL 显式 `<null>`，
  按 id 排序），覆盖 ID、owner/template/build 关联、文件字节、密码 hash 与关键状态。
- 输出只有 `table.column: digest differs` 定位，不含真实行/hash/凭据。

用固定官方 Coder v2.38.7 二进制初始化真实 schema、建合成账号、`pg_dump`/restore
（随机库，仅清理自己创建的库），运行 `scripts/review/r6j-database-probes.py`：

```text
rejects-two-missing-Coder-schemas   passed
official-schema-dump-restore        passed
password-hash-drift                 passed
file-data-drift                     passed
user-status-drift-control           passed
5 passed, 0 failed
```

## 2. counts-only 不再冒充恢复验收

`--execute` 恢复路径现在输出 `status=counts_only_not_acceptance` 并 **exit 2**，
附 `requiredFingerprintStep`（`--fingerprint --dsn-a <source> --dsn-b <restored>`）；
操作包把指纹比对列为强制门槛，行数相同不构成恢复通过。

## 3. PV/PVC 引用

`deploy/candidate-artifacts/runtime-pvc.yaml`：PVC `volumeName` 修为 `lab-platform-runtime`，
与 PV `metadata.name` 及 `claimRef{lab-coder-official, lab-platform-runtime}` 一致。
脚本读回：`pv lab-platform-runtime / claimRef lab-coder-official/lab-platform-runtime /
pvc lab-coder-official lab-platform-runtime / volumeName lab-platform-runtime`，断言通过。
W3 `check-scheduling.sh` 需渲染后的 candidate YAML 才能完整跑（未生成候选渲染，不伪造）。

## 4. 收尾产物（共同源码 ref `b5912e42bbf2121651b9a4a1851e31df78e56d24`）

新包（不覆盖旧包）：`/home/jay1an/coder/target-r6c/pack`

```sh
build-pack.py --candidate --official-coder-sha256 5f21f1f1…91859 \
  --source-ref b5912e4 --coder <official coder> --terraform <tf 1.17.1> \
  --helper target-r6c/bin/lab-policy-helper --providers target-r6c/mirror \
  --require-providers coder,kubernetes,external --output target-r6c/pack
# exit 0；verify exit 0
```

组件 SHA：lab-policy `a5dfc9b2…a8d5a60`、helper `04c5306e…c77be9ad`、
runtime `f38c15be…796384634`、resources `8219ca34…84254d0`。包内三 provider
（coder 2.20.0、kubernetes 2.38.0、external 2.3.4），zip 0644、provider ELF 0755。
镜像仍未构建/无 digest，不写完成。

## 5. 待联合验收

真实 Coder 备份恢复（PG18.6）、Secret/目录、PVC apply、W3 渲染后 scheduling 检查、
镜像构建与 digest 回填。回滚：回退 `b5912e4`，删除新包目录即可，不删旧资产/PVC/数据。
