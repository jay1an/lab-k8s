# W4 R46 第三轮：送审、文件选择、导出与真实 Chromium 验收

日期：2026-12-16。源码提交 **`3bcbb14e`**（其前为 `dcf1286d` / `9d7df1c1`）。

## 变更

### 缺项说明与送审

- `workspace.js` 创建、草稿保存、退回后编辑均可填写“缺项说明”；`missingReasons` 作为字符串数组单独提交，`notes` 保持独立，二者不互相覆盖。
- 若创建时填写了缺项说明，创建后补一次 `/save` 持久化；提交时先保存当前表单，再以服务端返回 revision 调用 `/submit`。
- 提交失败后刷新详情并显示错误，保留已填原因与最新 revision；真实 Chromium 断言缺说明时保持 draft、出现错误提示，补齐两条说明后进入 review，revision 与 `missingReasons` 回读一致。
- 缺项说明、备注、退回原因、版本差异均在详情中显示。

### Nextcloud 文件导入

- 用当前用户 DAV `PROPFIND` 枚举个人盘 Documents、公共数据集 datasets、公共模型 models，解析 `oc:fileid`，不要求用户手填节点编号。
- 发送 `{nodeId: 正整数, path: 目标模板目录下相对路径}`；目录递归仅枚举用户选择的当前可读目录，保留层次；失败按项显示。
- 文件导入按钮、路径导航、刷新/返回根；个人盘和公共库均走真实 DAV/真实 `nodeId` 路径。
- 上传仍使用分片 `init/chunk/complete`，SHA-256 流式分片计算（不使用整文件 `arrayBuffer()`），失败项可重试。

### 管理员导出

- 台账、审核记录、文件清单、批量资料包入口；单篇资料包使用 `/export?paperId=...`。
- 批量 `POST /exports` 传 `type`、当前 scope/筛选（`search/title`、`year`、`publicationStatus`、`workflow/status`）和选中 `items`（paperId/version）。
- 轮询响应使用 `state`、`count`、`processed`、`downloadUrl`、`message`；`done/failed` 为终态时停止轮询，页面卸载停止计时；下载链接只接受本站相对路径，失败/过期显示错误。
- 管理员导出下载已在真实 Chromium 中以页面登录、点击“导出台账”、等待下载链接并通过页面 fetch 验证 200 非空字节。

### 改派与师生关系

- 论文改派候选只取该学生当前绑定导师（详情 `advisors` 或目录行），没有绑定导师时拒绝并提示；提交 `advisorUid/revision/reason`。
- 师生管理使用多选导师集合展示已绑定项并保留，提交 `studentUid/advisorUids/reason`；不静默单值覆盖。
- 目录支持搜索、limit/cursor 分页、加载更多、多候选姓名/登录名选择。

### 移除生产 fixture

- 删除 `templates/workspace.php` 的 `data-fixture`、`js/r46/workspace.js` 中 `fixtureData`/示例数据/演示分支及浏览器 fixture 入口；生产 UI 只走 W2 API。

### 真实测试脚本

- `tests/r46_ui/real.py` 从 W2 **`e70e11a9`**、W3 **`977de1d5`** 的 `git archive` 提取应用与 Identity，叠加本树 UI；临时 Nextcloud 显式设置 `v2_enabled=true`，保留 W1/W2/W3 真实组件。
- `run.sh` 运行 PHP lint、Node 语法、静态契约、真实 Nextcloud 34 Chromium；桌面与移动折叠应用菜单均点击“返回实验室门户”，断言 303 `Location: https://coder.lab.apple1ab.site/lab/`。

## 实测命令与结果

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint
bash deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_ui/run.sh

cd web/lab-portal
export PATH=/home/jay1an/coder/tools/bin:$PATH
npm run test -- src/tests/r45-cloud.test.tsx src/tests/r46-portal.test.tsx
npm run typecheck

cd /home/jay1an/coder/development
W4_REF=3bcbb14eccd822f6a434230410f4739462e78feb bash scripts/review/r46/second.sh
```

结果：

- `run.sh` **PASS**：真实 Nextcloud 默认端验证
  - 建档 201，导师 `Teacher Two`、作者 `["Student One"]` 回读；
  - 上传 `01-论文材料/qa.txt`、下载字节一致；
  - 个人 DAV 文件（测试脚本生成）与公共库 `datasets/existing.txt` 经 `oc:fileid` 导入成功；
  - 无缺项说明提交保持 `draft` 并出现错误；填写
    `数据：理论研究无数据`、`代码：仅理论证明` 后提交进入 `review`，revision 递增、两项原因回读；
  - 桌面/移动应用菜单“返回实验室门户”点击返回 303 固定地址；
  - 管理员浏览器登录后点击“导出台账”，等待 `downloadUrl` 并下载 200 非空文件。
- 门户目标测试 **9/9**；`npm run typecheck` 通过。
- 中央 `second.sh` 退出码 **1**：W4 的 `PASS browser`；组合中仍由 W2/W3 引起的固定失败为
  `reject unbound advisor`、`101 MiB digest`、`revoked student list`、`revoked student upload`，
  不属于本次 W4 文件。W4 浏览器用例在中央环境因未预置个人测试文件而跳过个人导入，
  公共库导入与送审/导出仍通过。

## 真实与模拟边界

- 使用中央缓存的临时 Nextcloud 34、SQLite、合成账号与临时目录；没有访问生产、真实账号、NAS、集群或真实 OIDC；临时实例已由脚本清理。
- 真实浏览器验证了学生建档、导师/作者回读、上传下载、个人/公共 DAV 导入（本树脚本）、缺项拒绝与补齐送审、管理员浏览器导出下载、桌面/移动门户菜单点击。
- 教师/管理员之外的角色页面与多导师改派未逐项浏览器点击；教师/管理员 `/me` 与真实 HTTP 角色数据已验证。改派候选与多选保留逻辑由源码/静态契约覆盖，合流后应补浏览器点击。
- 大文件只验证流式摘要实现与小文件链路，未做超大文件真实吞吐；导出 `failed/过期` UI 终止和下载失效分支未制造真实失败任务测试；`second.sh` 的 W2/W3 失败项不由 W4 修复。
- headless 环境缺少中文字体，截图中文显示为方框，不能据此做中文视觉结论；仅使用布局/交互/桌面移动菜单可点击性结论。截图路径：
  - `/home/jay1an/coder/target/r46-real/student-desktop.png`
  - `/home/jay1an/coder/target/r46-real/student-mobile.png`

## 遗留风险

- W2/W3 当前固定增量的权限、绑定改派、分片摘要与大文件问题仍使中央联合检查整体失败；W4 不应以组合脚本通过作为正式合流前提。
- 真实生产 OIDC、独立备份、W1 回执/NAS 验收未覆盖；导出失败/过期与超大文件需后续验收。
- 中央 `second.sh` 使用的浏览器脚本不创建个人盘测试文件，个人导入在中央仅跳过；本树 `run.sh` 的 `real.py` 会创建并验证个人导入。

## 回退

- 回滚 `3bcbb14e` 的 A 工作区 JS/CSS/模板/测试变更，保留旧 `templates/index.php`、W2 路由、论文数据和归档回执。
- `portal_link`、门户入口与上一轮提交保持可用；停用 `portal_link` 即可移除返回入口。
- 本次无数据迁移、无生产写入、无删除用户文件；所有新增入口仍受门户配置和 Nextcloud 权限控制。
