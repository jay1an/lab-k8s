# W1 R45-04：公共库初始化与回退修正

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `a64096b2`；产品/测试/证据提交 **`6b1571c4`**（本报告另行提交）
- 仅改 `deploy/platform/nextcloud/library/` 与本报告；无 sudo/现场/NAS/中央写

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
python3 -B /home/jay1an/coder/development/scripts/review/r45/cloud-provision.py
cd deploy/platform/nextcloud/library
python3 -B -m unittest -v test_provision
python3 -B provision_integration_test.py
```

```text
cloud-provision.py: 2 tests OK (layout + readonly failure)
test_provision: 5 tests OK (preview, refusal, first/repeat/rollback, readonly failure/retry)
provision_integration_test.py: exit 0 (actual isolated Nextcloud OCC apply/rollback)
```

## 2. 修复内容

1. **统一计划/目录层次**
   - `plan()` 的 `upload_dirs` 现在列出 `Library Uploads`、`datasets`、`models` 三级的完整
     有序路径；`apply()` 直接消费同一计划，不再另造目录规则。
   - 已存在目录/文件保持；文件或 symlink 占位直接拒绝；新建目录属主取用户 `files` 目录。
   - 现有挂载必须源精确等于 `<nas_mount>/datasets|models`，且 applicable group 精确等于批准
     组、无其他用户；否则在写入前拒绝。

2. **先只读回读，后开放组**
   - 现有挂载先设置 `readonly`，通过 `files_external:list --output=json` 回读确认后才设置
     sharing/change check；新挂载先无组创建、只读回读，再 `files_external:applicable
     --add-group` 并回读组。
   - 每次 option/group/scan 命令都检查返回码；readonly 命令失败抛错且不授予组。
   - 新挂载创建前持久记录 intent；中断重启后能识别本工具创建的未分组挂载并恢复流程。

3. **状态/回退**
   - 修改前原子写入 state，保存 original 来源/组/挂载原始选项；重复 apply 不覆盖原始
     回退记录，也不重复 created mount。
   - `--rollback` 检查 delete/option 返回码和删除后回读；只删除本工具创建的挂载、恢复记录
     的旧选项、仅删除空的本工具创建目录，保留用户文件。
   - 命令失败会抛 RuntimeError，不再返回伪造的 `applied=true`。

## 3. 实际隔离 Nextcloud 34.0.6 provision 证据

`provision_integration_test.py` 复用临时 Nextcloud/SQLite/回环/合成用户：

- 初始 datasets/models：`readonly=false`、`enable_sharing=true`、
  `filesystem_check_changes=0`。
- 实际 OCC `provision.apply()` 后：两个挂载均为 `readonly=true`、`enable_sharing=false`、
  `filesystem_check_changes=1`；公共已有文件 PUT 返回 403。
- 实际 `--rollback` 后：恢复初始 `false/true/0`；state 文件保存原始记录；无 sudo，仅对
  测试进程的 root 检查与 `chown` 打补丁。
- 临时服务器/DB/用户/目录均清理；证据
  `deploy/platform/nextcloud/library/evidence-r45-provision-04.json`。

既有 `integration_test.py` 的公共库 DAV/发布器证据保持：100 MiB、分片、冲突、刷新失败重试、
组撤权等全部通过（`evidence-r45-library-03.json`）。

## 4. 未通过/现场待验

1. 真实 NAS NFS `link(2)`/只读容器挂载、服务账号 ACL 未测；隔离为本地临时卷。
2. 真实 Nextcloud 容器路径/OCC（非 SQLite 临时实例）、实际 provider 组 ID、数据目录属主
   未现场执行；脚本对真实 OCC 的命令仅按已知语法提供，现场 `--apply` 由统筹执行。
3. Coder 工作区 `/datasets`、`/models` 物理 NFS 只读视图未测；本轮只验证 Nextcloud 实际
   mount 选项和回退。
4. 真实挂载 **没有** 被本工具按新建流程现场测试；隔离仅测试已有挂载选项设置/回退，
   新建挂载/组授予的顺序由 fake OCC 单测覆盖。
5. 现有生产挂载若缺少 datadir/applicable_groups 回读字段，脚本会拒绝而不是猜测；需现场
   先确认 `files_external:list` 输出。
