# W2 R45 论文归档现场兼容（04）

源码提交：`79c24a12`。从 `454924b4` 继续；仅改 `deploy/coder-candidate/r45/thesis`。

## 复跑

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
qa=/home/jay1an/coder/development/scripts/review/r45
python3 -B "$qa/cloud-edge.py" W2          # exit 0
python3 -B "$qa/cloud-regression.py" W2    # exit 0
(cd deploy/coder-candidate/r45/thesis && python3 -B -m unittest -v test_workflow) # 9 OK
bash "$qa/cloud-thesis.sh"                 # exit 0
```

`cloud-thesis.sh` 输出：

```text
R45 Nextcloud integration PASS: 34.0.6 + groupfolders 22.0.7, WebDAV/isolated archive
{"status": "queued_for_watcher", "batch": "first"}
{"status": "queued_for_watcher", "batch": "first"}
```

## 1. 教师组：受信配置与本地隔离组分离

`nextcloud_thesis.py` 不再硬编码显示名：

- 认证 UID 仍先由 Nextcloud OCS `/ocs/v2.php/cloud/user` 核对；
- 教师身份来自受信配置：
  - `LAB_THESIS_TEACHER_GIDS`：现场 provider 的实际教师 GID；
  - `LAB_THESIS_OIDC_PROVIDER_ID=1` 时派生
    `sha256("1_0_/lab-teachers")`（现场 provider 1 实测 GID）；
  - `LAB_THESIS_ISOLATED=1` 才接受隔离实例的本地组 `lab-teachers`。
- 生产不设置 isolated；仅显示名同名组不能单独授予教师归档权。
- 实际集成结果：
  - `admin2`（本地教师组 + 指定 Nextcloud admin）归档成功；
  - `teacher` 从 `lab-teachers` 移除、只保留 provider-1 派生 GID 后仍归档成功
    （真实 Nextcloud 集成脚本先确认 DAV 读取 200，再确认归档 queued）；
  - `platform` 只有普通平台组，归档被拒；
  - 学生本人归档由参考服务的教师/学生角色测试拒绝；CLI 也要求教师受信组。
- `run-nextcloud-integration.sh` 为隔离实例导出 `LAB_THESIS_ISOLATED=1` 与 provider ID 1；
  现场运行不得照搬 isolated。

## 2. 真实 DAV 文件名编码

- `nextcloud_thesis.py` 对用户、folder、文件名的**每个路径段**分别
  `urllib.parse.quote(..., safe='')`；不再把 `#` 当 fragment、空格/中文不合法路径。
- 集成脚本上传 `论文 #1.pdf`（百分号编码）后，教师确认归档并逐字节比较
  `final`；清单摘要由同一 snapshot 计算。
- 参考测试覆盖中文、空格、`#`、`%`、`MANIFEST.json` 拒绝；真实集成覆盖
  `论文 #1.pdf` 字节回读。
- MANIFEST 拒绝、重复确认幂等、首批不变和并发/重试保护保持。

## 参考服务与真实 Nextcloud 区分

- 参考服务（`workflow.py`）9 项单测：角色/撤权、保留名、Unicode 文件名、并发、失败重试、
  首批冲突。
- 真实 Nextcloud 34.0.6 + groupfolders 22.0.7：实际 WebDAV 上传/读取、真实
  groupfolder 权限、真实教师/指定管理员归档、真实 `论文 #1.pdf`；不是模拟 DAV 替代。
- 真实组文件夹仍使用组级 write/read（无 delete/share），未启用高级 ACL。

## 未测/现场待办

- 未在线上 Keycloak/provider 执行真实教师 GID 获取；现场须从已安装
  `user_oidc:provider` 读取实际 provider ID 并设置 `LAB_THESIS_TEACHER_GIDS`，不能只填
  `lab-teachers` 显示名。
- 未验证真实认证后的 Nextcloud Web 文件页面；真实文件操作为 WebDAV 和归档脚本。
- 未接 NAS/历史论文/真实 watcher、未操作现场或中央目录。
- r8-admin 的现场 Nextcloud 本地 admin 组与真实 Keycloak 批量开通仍由统筹现场操作。
