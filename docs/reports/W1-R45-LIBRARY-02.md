# W1 R45-02：公共库持久刷新、完整上传校验与 Nextcloud 实测

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `70a13f27`；产品/测试/证据提交 **`29b55158`**（本报告另提交）
- 中央基线 `b32888fd`；未读现场凭据、未 sudo、未改 NAS/Nextcloud/Coder
- 只改 `deploy/platform/nextcloud/library/` 与本报告

## 1. 复现命令

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
python3 -B /home/jay1an/coder/development/scripts/review/r45/cloud-regression.py W1
(cd deploy/platform/nextcloud/library && python3 -B -m unittest -v test_publisher)
python3 -B deploy/platform/nextcloud/library/integration_test.py \
  --output deploy/platform/nextcloud/library/evidence-r45-library-02.json
```

结果：

- 中央 W1 回归：`file mode 0o644 refresh attempts 2`；退出 0。
- 本地单测：**12 tests OK**。
- 隔离 Nextcloud/WebDAV：退出 0；结果见 §3。

## 2. 本次实现

### 持久刷新

- 发布成功后先把目标写入 `state.json` 的 `pending_refresh`，再执行 `refresh_command`。
- 刷新失败、超时或进程重启后，下一次 `process()` 仍会重试 pending；成功后清空，之后无新
  发布不再执行空转刷新。
- 状态写入使用文件锁+唯一临时文件原子替换；发布器进程锁防止两个进程同时修改状态。
- 中央回归模拟首刷失败、重启后成功：尝试次数从 1 变 2，目标字节保持 `done`，模式 0644。

### 完整上传/原子发布

- 读取前记录源 `size/mtime_ns/ctime_ns/inode`；复制完成、link 之前再次核对；期间变化则删除
  暂存文件、不发布，记录 error 下轮重试。不能只凭静置时间判定完成（`settle_seconds` 只是
  附加安静期）。
- 私有 staging 与 `nas_root` 必须同 `st_dev`；完整文件 fsync，暂存文件设置 0644，目录 0755，
  然后 `link(2)` 原子进入公开库；已有目标 `EEXIST` 为冲突，旧字节不变。
- 公共库不存在可写 external mount；学生通过私有上传目录提交；发布器只写两个批准库。

### 授权名单与撤权

- 支持 `submit_members_command` + `submit_group` 从 Nextcloud 可信组成员读取；
  `group:list --output=json` 实际输出 `{"lab-students":["student1",...]}`。
- 每轮重新读取；命令失败、组缺失或空名单 fail-closed，不发布。学生从组移除后下一轮停止
  扫描其上传目录；其 pending refresh 仍独立可重试。
- `submit_users` 仅作为本地兼容 fallback，不作为生产授权来源。

## 3. 隔离 Nextcloud/WebDAV 实测

`integration_test.py` 用中央 `target/review-r45.Q8MXYK2w/prep.sh` 和 34.0.6 cache，临时
SQLite、临时本地卷、回环 HTTP、临时 student1/student2；全部临时资源在结束时删除。

| 检查 | 结果 |
|---|---|
| `/status.php` | 200 |
| 公共 datasets 初始读取 | 200 |
| 公共已有 PUT/DELETE/MOVE/COPY | 403/403/403/403 |
| 公共分享创建（permissions=31） | 403 |
| 新文件上传/发布/公共读取 | 201；公共 200；跨用户 200；旧字节保持 |
| 目标文件模式 | `0o644` |
| 同名冲突 | 旧公共文件不变；学生 2 源文件保留 |
| 并发同名发布 | 两个发布进程均退出 0；目标为其中一个内容；观察到 conflict |
| 分片上传中断 | 仅 PUT 分片、未 MOVE：目标不存在 |
| 分片上传完成 | 3 分片 MOVE + 发布；公共读取 200，字节匹配 |
| 100 MiB 直传 | 上传 201；发布；公共 200；大小 104857600；SHA-256 匹配 |
| 刷新首次失败/重启/再次 | 尝试 1→2，之后不再增加；`refresh_attempts_after_success=2` |
| `.part`/隐藏/`papers/` | 不进入公共库 |
| 移除 student2 的 lab-students | 新 `revoked.txt` 不发布、目标不存在 |
| 临时资源 | 服务器/DB/用户/目录/state 已清理 |

完整输出：`deploy/platform/nextcloud/library/evidence-r45-library-02.json`

## 4. 单元测试（12 项）

覆盖：嵌套发布、已发布跳过、冲突保留旧+源、并发同名、隐藏/`.part`/symlink/论文忽略、
静置等待、错误重试、刷新 hook、刷新失败跨重启+成功后空转、刷新超时恢复、复制期间源变化拒绝、
可信组成员撤权、文件/目录可读权限。

## 5. 部署与回退

- 公共 `/datasets`、`/models` 继续为 Nextcloud 只读 external mounts，来源
  `192.168.1.201:/nas/datasets`、`/nas/models`；设置 `readonly=true`、
  `enable_sharing=false`、`filesystem_check_changes=1`（或配置刷新）。
- 按实际学生 UID 建 `Library Uploads/{datasets,models}`；配置
  `submit_members_command`、实际 `submit_group`（provider GID/真实组 ID）、`nas_root`、
  同文件系统私有 `staging_root`、`state_dir`。
- 服务账号需：读批准上传子树；写私有 staging 与两个目标库；不能读/写备份、归档、其他用户
  数据或整个 NAS。发布目标 0644/目录 0755；Coder 工作区读取身份需对 NAS 批准的两个目录有
  读取 ACL；**不得为此放宽整个 NAS**。
- 回退：先停 publisher；保留全部公共文件和源上传/冲突源；恢复原 mount 选项；不删除 Coder
  工作区、NAS 归档或用户数据。源码不提供删除公共文件的回退动作。

## 6. 未通过/现场待验

1. 真实 NAS 的 `link(2)`/NFSv4.1 语义、staging 与目标同文件系统、服务账号 UID/ACL 未测；
   隔离测试是本地文件系统。
2. Coder 工作区 `/datasets`、`/models` 的物理只读 NFS 视图未在本轮实测；已验公共 Nextcloud
   只读轨道和目标 0644，物理卷需现场同源核对。
3. 实际 `lab-students` provider 组 GID、W2 组/UID 映射未在现场读取；配置为实际组 ID，不用
   显示名。
4. 生产 Nextcloud 的真实挂载 ID、PHP 上传限制、前端分片策略和 100 MiB 浏览器上传需现场；
   隔离测试直传设置为 PHP 256M，分片走真实 `/remote.php/dav/uploads/`。
5. 论文归档服务边界未改；发布器只按路径忽略 `papers/`，不提供论文提交/教师归档实现。
6. 本包未执行任何真实发布；`papers/`、实体 NAS、旧挂载/归档、Coder 均未触碰。
