# W4 R46：Nextcloud 原生论文界面与门户双向入口

日期：2026-12-16。工作树 `w4-round6-joint`；源码 **`b7a6ff80`**。

## 变更路径

- `web/lab-portal/src/components/AppShell.tsx`：侧栏“Nextcloud 网盘”分组与
  “打开 Nextcloud 网盘”入口；保留 Coder 工作区/模板、个人盘入口。
- `web/lab-portal/src/pages/OverviewPage.tsx`：总览“Nextcloud 网盘/我的文件”卡片；
  复用 `src/lib/cloudDrive.ts` 的 HTTPS 根、开关与公共库/论文入口，不重复根链接。
- `web/lab-portal/src/pages/GuidePage.tsx`：指南同步 Nextcloud 网盘、公共库与论文入口说明。
- `web/lab-portal/src/tests/r45-cloud.test.tsx`、新增
  `web/lab-portal/src/tests/r46-portal.test.tsx`。
- 新增（A）：
  - `deploy/coder-candidate/r45/thesis/lab_papers/templates/workspace.php`
  - `.../js/r46/workspace.js`
  - `.../css/r46/workspace.css`
  - `.../tests/r46_ui/run.sh`、`ui.test.mjs`
- 新增独立应用 `deploy/platform/nextcloud/portal_link/`：
  `appinfo/info.xml`、`appinfo/routes.php`、`lib/AppInfo/Application.php`，
  使用公开 `OCP\INavigationManager` 注册全局“返回实验室门户”链接；
  不修改核心、不注入 DOM、不转发 token。

## 门户行为

- 侧栏与总览提供清晰的“Nextcloud 网盘”按钮，使用同一实验室账号，不提供第二套
  账号/密码，不替换个人盘；论文直达仍由独立能力开关控制。
- 公共库默认直达 `/apps/lab_library/datasets`、`/apps/lab_library/models`；
  `VITE_CLOUD_LIBRARY_ENABLED=disabled` 关闭直达时仅提示在 Nextcloud 网盘浏览有权限目录；
- 论文开关默认关闭；开启为 `/apps/lab_papers/`，说明按发表年份管理、学生只看本人、
  教师按年管理和确认；不出现毕业/期刊/会议分类；
- 保留旧 `Library Uploads` 移除后的无旧路径文案。

## Nextcloud 工作台

`workspace.php` 是 W4 自有模板，使用 Nextcloud `Util::addStyle/addScript` 加载
`css/r46` 与 `js/r46`，输出 `data-api-base`、`data-request-token`，不覆盖旧
`templates/index.php` 或 W2 路由。

工作台包含：

- Nextcloud 内容区内的“论文归档”标题、范围标签：我的论文、待我审核、档案库、
  师生管理；
- 新建论文：导师、标题、全部作者、发表状态、发表日期、刊物/会议、DOI、项目、
  缺项说明；
- 按年份、流程、发表状态、标题/作者搜索筛选；
- 详情显示发表状态、流程状态、独立备份状态、归档编号/版本/修订、作者、导师、
  退回原因、缺项说明、历史；
- 论文材料区域：拖放文件/目录、文件选择、目录选择、新建目录、从个人文件/公共库
  导入、预览、重命名、删除；文件分片上传使用 `init/chunk/complete`，按返回
  `offset` 续传，失败显示可重试项，进度显示在上传列表；
- 操作按钮由服务端 `actions` 决定：保存、提交、退回、确认、修订、改派；
  退回/修订/改派要求填写原因，不显示不存在的操作；
- 管理员导出/批量导出入口，调用 `/export`、`/exports` 并轮询导出进度；
- 空态、`Documents` 属于个人 Nextcloud 空间的说明、缺姓名提示、重名显示登录名、
  深色/浅色变量、窄屏与中文长文件名换行、原生按钮键盘可达。

## 验证命令与结果

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint/web/lab-portal
export PATH=/home/jay1an/coder/tools/bin:$PATH
npm run test -- src/tests/r45-cloud.test.tsx
npm run test -- src/tests/r45-cloud.test.tsx src/tests/r46-portal.test.tsx
npm run typecheck
npm run build:review

cd /home/jay1an/coder/worktrees/w4-round6-joint
bash deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_ui/run.sh
```

结果：

- `r45-cloud.test.tsx` 7/7；加上 `r46-portal.test.tsx` 共 9/9；
- 全量 **176 passed / 17 skipped**；typecheck 0；
- `build:review` 通过：`index-BbFl2mx8.js`（402.63 kB）、fixture 构建；
- `run.sh`：PHP 语法检查、`node --check` 与 UI 契约静态检查通过
  （`R46 UI run.sh PASS`）；
- Chromium 133.0.6943.0 静态 fixture：桌面列表/详情/新建对话框/键盘、390px
  移动端和深色变量检查 PASS。截图为 fixture 页面（无真实 Nextcloud 顶栏/SSO）：
  - `/home/jay1an/coder/target/r46-ui/r46-light.png`
  - `/home/jay1an/coder/target/r46-ui/r46-mobile-dark.png`
  （本机 headless 环境缺少中文字体，截图中文显示为方框；布局与交互仍可检查。）

## 模拟范围/未覆盖

- **未运行真实 Nextcloud 34 + W2 API 联调**：本树没有 W2 新 API 控制器/合并后的
  `lab_papers_v2`，因此未做真实 OIDC、Nextcloud 顶栏/侧栏/主题、真实上传/续传、
  回执/归档、教师确认与管理员的端到端验证。JS 的 fixture 数据只用于隔离 UI 冒烟，
  不用于生产，真实按钮/数据仍由服务端 `actions` 与 API 返回决定。
- `portal_link` 应用仅通过 PHP 语法/静态契约检查；未安装进真实 Nextcloud 实例验证
  导航扩展注册。`lab_portal_url` 可通过 Nextcloud system config 覆盖，默认指向
  `https://coder.lab.apple1ab.site/lab/`。
- W2 的 `TemplateResponse` 需传入 `apiBase/requestToken`；W4 模板不提供 fixture
  变量给生产（`fixture` 仅在显式传入时启用）。若 W2 未在控制器注册资源，
  `workspace.php` 已在模板顶部调用 `Util::addStyle/addScript` 作为最小接线。
- 文件 diff、真实历史版本比较、真实台账导出字段、W1 的不可变归档/备份验证未在
  本轮完成；UI 只按 CONTRACT 的 `history`/`files`/`actions`/`backupStatus` 展示，
  不猜测缺失字段。预署名缺项、重名、教师筛选/管理操作的真实 API 联调待 W2。

## 合流依赖与回退

- 合流依赖：W2 的 workspace 路由与 v2 API、W2/W3 的 Identity\Directory 替身、
  W1 的归档/备份状态；中央需保留本树相对路径下的新增模板/JS/CSS/测试与独立
  `portal_link` 应用。
- 回退：删除/停用 `portal_link` 应用并还原门户入口与指南；回滚本提交的 A 文件
  不影响旧 `templates/index.php`、W2 路由、历史回执或档案；门户各开关均为配置级，
  关闭 `VITE_CLOUD_LIBRARY_ENABLED` / `VITE_CLOUD_PAPERS_ENABLED` / 网盘总开关
  即可隐藏对应入口，不迁移/删除任何材料。
