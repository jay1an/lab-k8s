# W1 R49-02：严格候选/证据校验与元数据安全备份

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `d0805e29`；源码/测试提交 **`47ab3769`**；本报告另行提交
- 仅改 `deploy/platform/exchange/` 与本报告；无 sudo/现场/真实账号/数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage/deploy/platform/exchange
python3 -IB -m unittest discover -s tests -v
git diff --check

cd /home/jay1an/coder/worktrees/w1-platform-storage
bash /home/jay1an/coder/development/scripts/review/r49/combine.sh \
  Joint.test_handoff Joint.test_unverified Joint.test_claim Joint.test_manifest_name Joint.test_namespace
```

```text
exchange unittest: Ran 3 tests ... OK
git diff --check: clean
combine.sh:
  test_handoff ok
  test_unverified ok
  test_claim ok
  test_manifest_name ok
  test_namespace ok
Ran 5 tests ... OK
```

## 2. 修复

### 严格验证器

- 每个证据项只有显式 `status == "verified"` 才可能通过；`unverified`、缺失、畸形和 failed
  一律使 `publishable=false`。
- verifier 不再只看 NFS 字段/证据标志，还重新生成并逐项严格比对候选：
  - PV/PVC 名称、`claimRef`、`pvc.spec.volumeName`、Retain、空 StorageClass、ReadWriteMany、
    NFS server/path、mountOptions、容量、annotations 与 generation；
  - 绑定列表经共享契约重新校验：storage_id/coder_uuid/nc_uid/posix_uid 唯一且有效，
    posix_uid 为普通 UID、非 0/99，generation 为正，enabled 正确；
  - 任一候选字段改动（含 `pvc.spec.volumeName` 或被篡改 claimRef）都会判失败，不能发布。
- 证据字段类型和值严格检查：UID 对、root/跨用户互拒、节点 allowlist、workspace 111/2049
  timeout/denied/blocked、配额整数相等/EDQUOT、ENOSPC 无残留、备份摘要 64 位十六进制且
  一致、错人/覆盖拒绝和单用户删除保护；缺失或错误字段阻断。

### 每用户命名空间

- `pvc.metadata.namespace` 和 `pv.spec.claimRef.namespace` 均为 `coder-u-<coder_uuid>`；
  不再产生共享 `coder-exchange` 命名空间。
- claim/PV 名称继续为 `exchange-<storage_id>`，不共享 claim；跨用户绑定不能复用命名空间
  或 claim 名。
- 旧 `namespace` 参数保留为兼容入口但输出始终按绑定分用户，默认仍 `enabled=false`。

### 备份元数据与载荷分离

- 快照载荷目录保持用户原始文件树；元数据保存在同级的 `<snapshot>.manifest.json`，不再写入
  用户根下的 `backup-manifest.json`。
- 用户自己名为 `backup-manifest.json` 的文件可被备份并原字节恢复（新增测试）。
- 恢复严格校验：manifest binding 与恢复 binding 完全一致；相对路径安全；解析后不越出快照
  根；拒绝符号链接/特殊文件；逐文件 SHA-256/大小核对；目标已存在拒绝覆盖；父目录缺失/
  symlink 拒绝。
- 备份遍历使用 `os.walk(onerror=raise)` 并显式拒绝 symlink/特殊文件，读失败不再静默漏备。
- 两个不同快照（含用户同名元数据文件及另一快照）可分别独立恢复，互不覆盖。

## 3. 实际/模拟边界

- 本机临时目录、合成 binding/evidence；`combine.sh` 使用中央临时组合与 W2/W3 当前树，仅运行
  指定 W1 用例，不代表完整现场验收或全部组合测试通过。
- 没有连接真实 NAS/集群/工作区/Nextcloud、没有真实 UID 切换、配额、满盘、网络策略或异机
  备份；这些仍需现场验证。
- `verify.py` 校验的是结构化证据与候选一致性，不能替代现场 NFS/网络/备份探针；所有未验证
  项仍阻止发布，默认关闭策略未改。
- 现有 `/nas`、个人盘、公共库、旧档案、其他 worker 文件均未改动。

## 4. 联调依赖与回退

- 联调依赖 W2 实际 binding/registry 输出和 W3 工作区会话；本轮仅在临时组合中验证 W1 接口。
- 真实现场还需 `CHECKLIST.md`：独立 NAS export、普通 UID 保留、root_squash、节点范围、
  111/2049 网络隔离、配额/满盘、备份域/加密/恢复证据。任何未 verified 项不得发布 PV/PVC。
- 回退：保持候选 `enabled=false`，停用/卸载新增 exchange 候选，保留导出、备份和用户数据；
  不删除 `/nas`、个人盘、公共库或旧档案，不改现有 UID 映射。备份/恢复操作只针对临时目标，
  拒绝错人和覆盖。
