# W1 R45：Nextcloud 公共库与自动发布

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`，从 `e069412` 继续
- 新增 `deploy/platform/nextcloud/library/`：atomic publisher、部署配置/unit、测试、隔离证据
- 无现场 NAS/Nextcloud/Coder 写入、无 sudo；只用临时目录和回环实例

## 1. 产品设计

- Public `/datasets`、`/models` 继续是 `192.168.1.201:/nas/datasets`、`/nas/models` 的
  Nextcloud **只读** external mounts（与 Coder 工作区同源）；不把可写 mount 直接作为公共库。
- 每名批准学生有私有上传目录
  `<data>/<uid>/files/Library Uploads/{datasets,models}`（UI：Library Uploads → datasets/models）；
  通过普通 Nextcloud/WebDAV 上传。发布程序只扫描这两个根和配置的 `submit_users`。
- `publisher.py`：
  - 只接受这两个库、非隐藏、非 `.part`、非 symlink 的普通文件；忽略 `papers/`、个人文件、
    隐藏/临时文件和所有其他目录
  - 完整源文件复制到 NAS 同文件系统的私有 `.lab-library-staging`，fsync 后 `link(2)` 到目标；
    `EEXIST` 即冲突，不覆盖旧文件；公共目录从不出现半成品/临时文件
  - 成功后保留源文件；冲突时旧公共文件与提交源都保留；状态记录 source identity/hash
  - 目录层次保留、并发同名只允许一个 link 成功；异常写状态并下轮重试；稳定期/`.part` 避免
    中断上传被发布
  - 支持 `--config` 和固定 argv `refresh_command`；系统服务单实例
- 论文边界：公共库发布不触发也不调用归档服务；`Library Uploads/papers` 不扫描；现有论文
  归档继续由教师/原归档服务负责。

## 2. 隔离 Nextcloud/WebDAV 实测

临时 Nextcloud 34.0.6.2 + SQLite + PHP8.3，回环、临时本地目录/用户（无 NAS）：

| 检查 | 结果 |
|---|---|
| 学生/另一学生公共读取 | 200 / 200 |
| 公共已有文件 PUT / DELETE / MOVE / COPY | 403 / 403 / 403 / 403 |
| 上传目录 MOVE 到公共库 | 403 |
| 另一学生上传目录读取 | 404 |
| 新文件 / 嵌套目录 / 5MiB 文件 | 201 上传，发布后公共 GET 200，5MiB 字节一致 |
| 同名冲突（学生 2） | 公共旧字节不变，两个源均保留 |
| `.part`、隐藏/symlink、`papers/` | 未进入公共库 |
| `filesystem_check_changes=1` 自动可见 | 发布后下一次请求公共读取 200，无需手工 scan |
| `occ files:scan --all` | 同样可见，作为后备刷新 |
| 临时资源 | 用户/DB/目录/HTTP/state 已清理 |

证据：`deploy/platform/nextcloud/library/evidence-r45-library.json`

## 3. 部署候选 / 回退

`library/README.md` 给出：

- `files_external` 现有 `datasets/models` 设置 `readonly=true`、`enable_sharing=false`、
  `filesystem_check_changes=1`；不在公共库建立可写 mount
- 按实际 UID 建立 `Library Uploads/{datasets,models}` 并 `occ files:scan <uid>`
- `publisher.json` 配置 `inbox_root`、`nas_root`、`staging_root`、`state_dir`、
  `submit_users`、`settle_seconds`、可选 fixed-argv `refresh_command`
- systemd unit 使用专用账号；服务需读上传子树、只写 publisher 的 NAS staging 和目标库；
  staging 与 `nas_root` 必须同文件系统
- 回退：先停 publisher，保留全部公共文件和源上传文件/冲突源，恢复原 mount options；
  不删除 Coder 工作区、NAS 归档或用户数据

## 4. 测试

```text
cd deploy/platform/nextcloud/library
python3 -m unittest test_publisher -v
--- PASS: test_conflict_preserves_existing_and_source
--- PASS: test_error_then_retry
--- PASS: test_partial_hidden_symlink_and_papers_ignored
--- PASS: test_publish_nested_and_readback
--- PASS: test_refresh_hook_runs_after_publish
--- PASS: test_settle_waits_for_stable_file
--- PASS: test_concurrent_same_name_one_wins
Ran 7 tests ... OK
```

## 5. 仍需现场

- 真实 NAS `link(2)` 语义、staging/目标同文件系统、服务账号 ACL 和 NFS 写权限
- 实际 `lab-students` UID 列表/group 来源；W2 实际组 ID 与现有只读挂载
- Coder 工作区 `/datasets` `/models` 与 Nextcloud 公共库同源只读可见性
- Nextcloud 生产挂载属性、实际学生 WebDAV/UI、5/100MiB 与大文件、真实发布后刷新
- 现场旧文件/原挂载/归档服务保持不变；本包未修改真实 NAS 或 Nextcloud
