# W2 R45 论文归档（多篇论文与 lab_papers）papers

源码提交：`cb98461f`。从 `94f67a44` 继续；仅改 `deploy/coder-candidate/r45/thesis`。

## 已完成/复跑通过

- `cloud-edge.py W2`：exit 0；
- `cloud-regression.py W2`：exit 0（首批冻结、后续变更 409）；
- `test_workflow.py`：9 tests OK（保留名、Unicode 文件名、并发、重试、撤权）；
- `cloud-thesis.sh`：exit 0，真实 Nextcloud 34.0.6 + groupfolders 22.0.7：
  - 教师受信 GID（含 provider 1 派生 GID）可归档，本地显示组只在
    `LAB_THESIS_ISOLATED=1` 接受；
  - admin2（教师组+指定 admin）可归档；platform 普通用户被拒；
  - 真实 DAV `论文 #1.pdf` 字节读取/归档；
  - 重复确认幂等、首批不变。

## 新增 lab_papers 应用

文件：`deploy/coder-candidate/r45/thesis/lab_papers/`

- `appinfo/info.xml` / `routes.php`；
- `lib/Controller/PageController.php`：
  - Nextcloud 登录用户、服务端组检查；
  - 学生 GID/教师 GID 按 provider 1 派生（`sha256("1_0_/lab-students")` 等）；
  - 只有学生组可提交；教师组可看全部并确认；平台管理员不自动教师/管理员；
  - 每次提交生成不可变 `submission_id`，标题/类别/正文/发表信息/DOI/附件分开保存；
    同一学生可多篇，同题同文件名不覆盖；附件摘要 SHA-256；
  - 学生页只返回本人；下载端点按 owner 或教师校验；无分享/跨人列表；
  - 教师确认按提交 ID 独立，冻结附件摘要；先写 watcher 不可见临时目录再 rename 到
    `archive-receive/<submission_id>/`，写 `MANIFEST.json`；重复同摘要幂等，冲突保留
    首批；不写最终归档；
  - `MANIFEST.json` 附件名拒绝；接收目录由 `LAB_PAPERS_RECEIVE` 配置；
  - CSRF token 由 `CsrfTokenManager` 生成并随表单提交。
- 页面中文导航「论文归档」、表单、我的论文、教师确认按钮。

## 实际验证状态

- 真实 Nextcloud 集成验证了既有 groupfolders 两学生隔离、教师/指定管理员、保留名/拒绝
  和归档脚本；这些结果用于新应用的权限/接收约定。
- **lab_papers 应用本身的 Web 会话提交测试未通过**：隔离 Nextcloud 本地登录返回
  303 回到 `/index.php/login?...`，会话未建立（`lab_papers_test.py` 记录）。因此本轮没有
  把“浏览器提交→教师确认→多篇独立入队”的真实 Web 结果写成通过；这是未完成项。
- 保留参考服务单 owner 单论文路径；多篇由新应用按 submission_id 实现，但尚无真实 Web
  验证。

## 部署/回退

- 部署：将 `lab_papers` 目录放入 Nextcloud apps，`occ app:enable lab_papers`；设置
  `LAB_PAPERS_PROVIDER_ID=1`、`LAB_PAPERS_RECEIVE=<watcher 暂存目录>`；教师/学生用
  provider 派生 GID 或显式受信配置，不能按显示名授予。
- 回退：`occ app:disable lab_papers`；保留 `data/lab_papers` 元数据/附件与任何旧归档；
  移除 app；不删除历史论文/最终归档；不触碰既有 groupfolders 论文流程。
- 旧内部路径/历史数据不改名，旧归档 watcher 不直接复用；确认只写独立 receive。

## 未完成/现场待验

- lab_papers 真实登录/CSRF/浏览器提交与教师确认未通过本地集成；需修复 Nextcloud 本地
  会话登录后重跑。
- 旧论文入口与新 app 的并行/历史数据导入、真实 watcher、NAS、现场 Keycloak 账号、
  r8-admin 本地 admin 组待统筹。
- 未使用 sudo/现场账号/真实凭据/真实 NAS；未写中央目录。
