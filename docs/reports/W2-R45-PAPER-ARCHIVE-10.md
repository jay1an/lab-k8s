# W2 R45 论文归档网页、撤权与重复交付（10）

源码提交：`0c5adeee`。从 `816d3c45` 延续；仅改 `deploy/coder-candidate/r45/thesis` 与报告。

## 实际复跑

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
python3 -IB /home/jay1an/coder/development/scripts/review/r45/cloud-paper-web.py
# PASS two submissions, one delivery
# Revoked student still sees submissions: False
# Requeued after watcher consumed delivery: False

python3 -IB deploy/coder-candidate/r45/thesis/browser_lab_papers.py
# BROWSER PASS submit+confirm
# PASS Chromium lab_papers submit/confirm

python3 -IB deploy/coder-candidate/r45/thesis/lab_papers_http_test.py
# lab_papers HTTP security/state PASS

bash /home/jay1an/coder/development/scripts/review/r45/cloud-thesis.sh
# R45 Nextcloud integration PASS ...
(cd deploy/coder-candidate/r45/thesis && python3 -B -m unittest -q test_workflow)
# Ran 9 tests OK
```

## 修复

- `lab_papers` 控制器改用 `OCP\AppFramework\Http\Attribute\NoAdminRequired/NoCSRFRequired`；
- 依赖注入 `IConfig`、`IURLGenerator`，移除 `OC::$server->getConfig` 与旧
  `Util::linkToRoute`；
- 仅 GET 页面/下载标记 `NoCSRFRequired`；提交和确认 POST 保留 CSRF；
- 每次请求从当前 Nextcloud 会话读取用户并实时核验 provider 1 派生 GID：
  - 学生 `/lab-students`，教师 `/lab-teachers`；
  - 撤出学生组的旧登录列表/下载/提交均 403；
  - 撤出教师组后教师页面/确认均 403；
  - 平台管理员不自动教师；
- 论文按 submission ID 独立；同人同题同文件名可多篇，不互相覆盖；
- 持久状态 `PENDING`/`QUEUED_FOR_WATCHER`，不以接收目录是否存在判定交付；
  - watcher 取走接收目录后重复确认返回原状态、不重新入队；
  - 每 submission 文件锁串行并发确认；
  - 同卷隐藏 staging 复制、校验源/目标 SHA-256、写清单返回值和摘要、原子 rename；
  - 接收失败返回 503，不交付残缺包；移走阻塞后重试成功；
- 清单包含标题、类别、正文、发表信息、DOI、附件摘要；页面提供中文类别、提交时间、
  提交人和状态；学生不显示原始 UID/watcher 内部术语；
- 保留 `MANIFEST.json` 拒绝、重复确认幂等、历史/不可变文件不改写。

## 验证区分

- `cloud-paper-web.py`：真实 Nextcloud HTTP + 真实 OCS 登录/表单/确认；
- `browser_lab_papers.py`：缓存 Chromium + `playwright-core` 在隔离 Nextcloud 中实际
  浏览器登录、提交附件、教师确认页面（先前 CSP/空 body 已修复，使用定位器等待）；
- `lab_papers_http_test.py`：真实 Nextcloud HTTP 验证未授权直链 403、教师撤权 403、
  接收失败 503、恢复后并发确认（200）、清单正文/发表信息/DOI、两篇同名独立。

## 未测/现场

- 未接真实 watcher/NAS/历史不可变归档；未改现场账号、中央目录；无 sudo；
- 旧论文路径/历史数据迁移和 app 开关由统筹按现场流程执行；当前应用只写独立
  `LAB_PAPERS_RECEIVE` 或默认 `data/lab_papers/archive-receive`。
