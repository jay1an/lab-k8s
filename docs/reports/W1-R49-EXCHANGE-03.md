# W1 R49-03：恢复清单严格校验与畸形验证器修复

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `4061ff0e`；源码/测试提交 **`2548e5f7`**；本报告另行提交
- 仅改 `deploy/platform/exchange/` 与本报告；无 sudo/现场/真实账号/数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage/deploy/platform/exchange
python3 -IB -m unittest discover -s tests -v
git diff --check

cd /tmp
bash /home/jay1an/coder/development/scripts/review/r49/combine.sh \
  Joint.test_handoff Joint.test_incomplete_manifest Joint.test_lifecycle Joint.test_manifest_name
```

```text
exchange unittest: Ran 5 tests ... OK
git diff --check: clean
combine.sh (from /tmp, committed candidate extraction):
  test_handoff ok
  test_incomplete_manifest ok
  test_lifecycle ok
  test_manifest_name ok
Ran 4 tests ... OK
```

## 2. 修复

### 备份/恢复清单

- `Vault.restore()` 不再用 `manifest.get("files", [])` 把缺字段当成空列表。
- 发布前要求且验证：
  - schema=2、binding 与恢复 binding 完全一致、`snapshot` 与请求快照一致；
  - `files` 必须存在且为列表、`total_bytes` 必须为整数且非负；
  - 每行 path 必须安全相对路径、唯一，禁止重复/绝对/`..`/NUL/反斜杠；
  - 每行 size 为非负整数、sha256 为 64 位小写十六进制；
  - 文件数等于清单行数、逐行 size 总和等于 `total_bytes`。
- 在创建任何可见目标前，遍历快照载荷目录（`onerror=raise`、拒绝 symlink/特殊文件），
  要求载荷文件集合与清单集合完全一致：缺失、重复、删行或多余文件均拒绝。
- 真正空卷仅允许 `files=[]`、`total_bytes=0` 且载荷无文件；缺 `files` 的有数据快照按
  损坏拒绝，不返回 `verified`。
- 逐项复制到临时 stage、复核 SHA-256/大小后才原子 rename 到目标；出错删除 stage，目标
  不可见。保留原有错人、覆盖、相对路径/跨根/摘要校验和用户同名 `backup-manifest.json`
  恢复能力。

### 畸形验证器输入

- `verify()` 捕获畸形 candidate/evidence，始终返回 `publishable=false`，不会因缺少
  `objects` 或 UID 字段抛异常跳过检查；每个 evidence 检查独立捕获错误并判 failed。
- 空缺对象/UID 不再形成可通过的哈希/UID 比较；缺失对象时 NAS path/server 检查失败。
- 未改第二轮严格 `status=="verified"`、PV/PVC/claimRef/namespace/Retain/volumeName/
  generation 校验和默认关闭策略。

## 3. 未验证项与联调依赖

- 所有测试为本地临时目录、合成 binding/evidence；`combine.sh` 用中央临时组合和当前
  W2/W3 树运行指定用例，不连接真实 NAS/集群/Nextcloud/身份，不代表现场验收。
- 真实 NFS UID 保留、root_squash、节点范围、111/2049 网络隔离、配额/满盘、独立加密备份
  和异机恢复仍未验证；任何未 verified 项阻止候选发布。
- 现场 PV/PVC 发布、挂载与工作区联调依赖 W2 binding/registry 与 W3 工作区；本轮未改
  现存 `/nas`、旧档案、个人盘、公共库或中央服务。

## 4. 回退

保持候选 `enabled=false`，停止/卸载新增 exchange 候选，保留导出、备份和用户数据；不删除
现有 `/nas`、个人盘、公共库、旧档案或用户文件，不改现有 UID 映射。恢复只允许从完整清单
与匹配载荷到新目标，拒绝错人和覆盖；无法验证的备份不产生成功目标。
