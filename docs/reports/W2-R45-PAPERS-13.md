# W2 R45 按发表年份管理已发表论文（13）

源码提交：`f83c16c4`。从 `30643b42` 继续；仅改 `deploy/coder-candidate/r45/thesis`。

## 实际复跑

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
python3 -IB /home/jay1an/coder/development/scripts/review/r45/cloud-paper-web.py
# PASS same title across two years, selected year delivered once
# Revoked student still sees submissions: False
# Requeued after watcher consumed delivery: False

python3 -IB deploy/coder-candidate/r45/thesis/lab_papers_http_test.py
# lab_papers HTTP security/state PASS

python3 -IB deploy/coder-candidate/r45/thesis/browser_lab_papers.py
# BROWSER PASS submit+year filter+confirm
# PASS Chromium lab_papers submit/confirm
```

## 变更

- 移除毕业论文流程和类别选择；表单/后端/清单/测试不再依赖 `category`。
- 提交字段：标题、发表年份 `year`、附件；正文、发表信息、DOI 可选。
  - 表单年份默认当年；后端严格四位有效公历年，拒绝空值、非数字、未来年；
  - 允许补录往年；
  - 旧记录缺少年份时显示「年份待核实」，不猜测、不改写旧元数据。
- 列表按发表年份倒序分组、组内按提交时间倒序；默认全部年份。
- `GET /apps/lab_papers/?year=2025` 只看该年；无 year 返回全部；年份选项与计数仅在
  角色/所有权过滤后生成。
- 学生只见本人；教师/显式教师组管理员可筛选、下载、逐篇确认；提交后实时再核验组。
- 显示教师可见的提交人显示名（不回显原始哈希）；学生仅显示「本人」；状态区分为
  「待教师确认」和「已交付，尚未完成最终归档」，不向学生展示内部 watcher 术语。
- 保留 `/apps/lab_papers/` 路径、提交 ID 边界、接收目录按 submission ID 交付、持久状态、
  并发锁、失败重试、重复确认幂等、watcher 取走后不重复入队。

## 清单结构（顶层）

`MANIFEST.json` 顶层：

```json
{
  "submission_id": "<24 hex>",
  "owner_id": "<nextcloud uid>",
  "title": "...",
  "year": 2025,
  "body": "...",
  "publication": "...",
  "doi": "...",
  "files": [{"name": "论文 #1.pdf", "sha256": "..."}],
  "archived_by": "<teacher uid>",
  "state": "QUEUED_FOR_WATCHER",
  "immutable_submission": false
}
```

新记录顶层携带整数 `year`；旧记录无可靠 year 时为 `null`，不补猜。

## 浏览器证据（Chromium）

`browser_lab_papers.py` 使用缓存 `/tmp/chromium` + 中央 `playwright-core`，隔离实例中
实际完成：学生登录、提交 2025 论文、教师页面按年份 2024/2025 筛选（互不串年）、旧记录
显示「年份待核实」、教师确认 2025 论文并看到已交付状态。HTTP 验收另由
`cloud-paper-web.py` 和 `lab_papers_http_test.py` 覆盖非法年份、撤回组、未授权直链、
接收失败、并发确认和两篇同名跨年。

## 未验证/边界

- 未接真实 watcher/NAS/历史不可变归档，未迁移旧接收目录；
- 未操作现场账号、中央目录；无 sudo；
- 现场物理归档目录待中央核实归档程序后确定；当前按 submission ID 独立交付；
- 未重跑整套历史 groupfolders 大矩阵，仅运行本次论文相关检查。
