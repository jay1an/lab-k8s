# W4 R46 第二轮：真实表单、下载、目录与全局导航

日期：2026-12-16。源码提交 **`9d7df1c1`**；起点 `593e3e67`。

## 变更

### 门户

- `web/lab-portal/src/components/AppShell.tsx`：侧栏增加同层级“Nextcloud 网盘”分组和“打开 Nextcloud 网盘”；保留 Coder 工作区/模板、个人盘入口。
- `OverviewPage.tsx`：总览“Nextcloud 网盘/我的文件”卡片；复用 `cloudDrive.ts` 配置，不重复根链接。
- `GuidePage.tsx`、`r45-cloud.test.tsx`、新增 `r46-portal.test.tsx` 同步入口与说明。

### A（lab_papers）

- `templates/workspace.php`：W4 自有模板，`Util::addStyle/addScript` 加载 `css/r46`、`js/r46`，传 `apiBase/requestToken`，不覆盖旧 `templates/index.php` 或 W2 路由。
- `js/r46/workspace.js`：
  - 创建/保存统一传 `advisorUid`、`authors` 字符串数组；新建和草稿编辑表单使用可选导师姓名/登录名，不用手打 UID；
  - 统一下载 `/papers/{id}/download?fileId=...`；
  - 草稿/退回后的编辑表单、保存/提交（先保存再取返回 revision 提交）、退回原因、改派导师（`advisorUid`、`revision`、`reason`）；
  - `/directory` 支持 `{items,total,nextCursor}`、筛选和分页；`/assign` 传
    `studentUid/advisorUids/reason`；师生管理按页展示并可选多个候选；
  - 上传位置默认 `01-论文材料`，可选 8 个模板目录，避免文件落到论文根目录；
  - `init/chunk/complete` 按服务端 offset 续传，失败项可重试；文件预览走统一下载；
  - 大文件 SHA-256 使用 `StreamingSha256` 分片增量计算（1 MiB slice），不使用整文件
    `file.arrayBuffer()`；
  - 支持版本差异 `versionDiff/diff`、退回原因、缺项说明、备份状态、发表/流程/归档状态；
  - 采用 Nextcloud 顶栏/侧栏/主题变量/custom content 区域，移动端、键盘、中文长文件名。
- `css/r46/workspace.css`：仅作用于 `#lab-papers-r46`，Nextcloud 变量/响应式/深色/焦点样式。
- `tests/r46_ui/run.sh`：PHP lint、Node 语法、静态契约、真实 Nextcloud 34 Chromium 烟测；新增 `real.py`/`real-ui.cjs` 从中央 `git archive` 提取 W2 `3fb37a34` 应用与 W3 `1ddd4b46` Identity，叠加本树 UI 到私有临时实例。

### Nextcloud `portal_link`

- `appinfo/info.xml` 使用 Nextcloud 34 受支持的 `<navigations><navigation>`，注册
  `portal_link.page.redirect`、名称“返回实验室门户”、图标 `img/app.svg`；
- `lib/Controller/PageController.php` 仅从 system config `lab_portal_url`（默认
  `https://coder.lab.apple1ab.site/lab/`）生成固定 HTTPS 重定向，不接受查询/用户输入；
- 不使用核心修改、全局 DOM 劫持或 token 透传。

## 可复跑命令与结果

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint
bash deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_ui/run.sh

cd web/lab-portal
export PATH=/home/jay1an/coder/tools/bin:$PATH
npm run test -- src/tests/r45-cloud.test.tsx src/tests/r46-portal.test.tsx
npm run typecheck
npm run build:review
```

实测：

- `run.sh` PASS：
  - PHP lint + `node --check` + UI 契约通过；
  - 真实 Nextcloud 34 临时实例（W2/W3 归档叠加本树）：
    - “新建论文”通过表单创建，HTTP 201 回读 `advisor` 为 Teacher Two、
      `authors` 为 `["Student One"]`；
    - 文件上传 `01-论文材料/qa.txt` 后列表可见，下载 `/download?fileId=` 返回 200 且字节一致；
    - 论文页导航 API 存在“返回实验室门户”条目；访问 `portal_link` 返回 303
      `https://coder.lab.apple1ab.site/lab/`；
    - 学生桌面/390px 移动端、键盘 focus 通过；教师/管理员 `/me` 角色 profile
      经真实 HTTP 验证。
- 门户 `r45-cloud.test.tsx` + `r46-portal.test.tsx`：9/9 通过；全量 176 passed /
  17 skipped；typecheck 0；`build:review` 通过。
- 真实截图：
  - `/home/jay1an/coder/target/r46-real/student-desktop.png`
  - `/home/jay1an/coder/target/r46-real/student-mobile.png`

## 模拟/未覆盖

- 真实 Nextcloud 测试使用合成账号、临时 SQLite/Nextcloud 和 W2/W3 固定快照叠加本树；
  未访问现场账号、生产 Nextcloud、NAS、集群或真实凭据。
- 教师/管理员页面 tab 的浏览器点击路径未在最终烟测中逐项截图：真实 HTTP 已验证
  教师/管理员 `/me` 角色，W2/W3 合流后仍需中央用真实角色跑审核/管理页面；
- 仅验证小文件上传/下载和流式摘要代码，不声称已验证超大文件；批量导出实际资料包、
  失败记录、W1 回执/备份状态未在本轮真实环境覆盖；
- W2 首轮 `capabilities` 仍返回旧 `student/teacher/admin` 键，本树兼容新旧键；
  `directory` 旧实现可能返回数组，JS 同时兼容数组与 `{items,total,nextCursor}`；
  `import` 字段以本轮约定 `source/path` 发送，具体 W2/W3 更新需合流后复核；
- 真实 Nextcloud 中导航 API 已返回 `portal_link` 条目和固定 303 重定向；应用菜单
  的实际视觉/折叠菜单交互未在最终烟测中逐项点击截图，中央合流后复测。
- 生产发布、真实身份 OIDC、用户文件、旧版回执与不可变归档均未操作。

## 回退

- 回滚 `9d7df1c1` 的 A/portal_link 变更，或停用 `portal_link` 应用；门户还原
  Nextcloud 入口文案与测试；旧 `templates/index.php`、W2 路由、历史回执、论文/归档
  文件均未修改。新入口仍受 `VITE_CLOUD_DRIVE_ENABLED`、`VITE_CLOUD_LIBRARY_ENABLED`、
  `VITE_CLOUD_PAPERS_ENABLED` 控制。
