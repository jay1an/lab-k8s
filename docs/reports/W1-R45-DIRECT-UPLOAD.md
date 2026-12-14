# W1 R45：公共库页面直接上传（lab_library + 发布器衔接）

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `ae46886e`；产品/测试/证据提交 **`c0ffb67e`**（本报告另行提交）
- 仅改 `deploy/platform/nextcloud/library/` 与本报告；无 sudo、无现场/中央/NAS 写入

## 1. 交付入口与命令

Nextcloud 应用 `deploy/platform/nextcloud/library/app/`（app id `lab_library`）：

- 页面：`GET /apps/lab_library/datasets`、`GET /apps/lab_library/models`；无 rewrite 的实例实际为
  `/index.php/apps/lab_library/...`。导航注册「公共数据集」「公共模型」。
- API：`POST /api/init`、`POST /api/chunk`、`POST /api/complete`、`GET /api/status`、
  `POST /api/retry`。
- 真实 Nextcloud 登录会话、CSRF `requesttoken`、服务端组检查；`student_group` 默认
  `sha256("1_0_/lab-students")`，管理员组 `lab-library-admins`。普通教师不通过。
- 页面固定库名；客户端 UID/绝对路径/任意挂载名不接受。文件分片上传到用户文件树之外的私有
  `staging_root`；网页进程不写 NAS 公共库。
- 真实 Files 浏览 `/datasets`、`/models` 时由 `js/files.js` 注入「上传资料」链接；不改变
  Files 的只读限制。

复跑：

```sh
cd deploy/platform/nextcloud/library
python3 -B -m unittest test_publisher test_provision
python3 -B app_integration_test.py
```

结果：`Ran 21 tests ... OK`；`app_integration_test.py` 退出 0。

## 2. 实际隔离 Nextcloud HTTP 结果

使用中央 34.0.6 cache/`prep.sh`，临时 SQLite/HTTP/本地卷/合成学生；未使用现场数据。
真实登录 cookie 与 CSRF 的 HTTP 会话结果：

| 检查 | 结果 |
|---|---|
| 应用启用、页面 `/datasets` | 200，含 `#lab-library-app` |
| 导航条目 | 公共数据集/公共模型均出现；`/apps/files/?dir=/datasets` 200 |
| 普通教师 API init | 403（页面 200 仅显示无权限） |
| 学生 init/chunk/complete | 200/200/200；预发布状态 `ready` |
| 发布器处理后 | job `published`；公共 `GET` 字节匹配；源文件/chunks 已清理，job 记录保留 |
| 跨学生公共读取 | 200 |
| 公共已有文件 PUT | 403 |
| 学生 2 同名上传 | `conflict`，公开旧字节保留、学生 2 源保留 |
| 冲突重试 | `/api/retry` 200；仍 conflict，旧字节不变 |
| 分片中断（仅第 1 片） | 状态 `uploading`；运行发布器后公共目标不存在 |
| 完成分片 | models 目标发布；公共读取 200 |
| 100 MiB（20×5 MiB 分片） | 状态 `published`；公共 200；大小 104857600；SHA 匹配 |
| 超时未完成上传 | TTL=0 后下一 init 清理旧 job；新 job 保留 |
| 撤除 student2 组 | `/api/init` 403 |
| 页面/API 无浏览器 | HTTP 会话实测；浏览器二进制不可用，见 §4 |

证据：`deploy/platform/nextcloud/library/evidence-r45-app-direct-upload.json`

## 3. 发布器衔接与清理规则

- App job 格式：`<staging>/jobs/<id>.json`、chunks、assembled `<staging>/files/<id>`；发布器配置
  `staged_jobs_root`、`staged_files_root`、`job_ttl_hours`（示例
  `app/publisher.app.example.json`）。
- 发布器只处理当前授权组用户的 `ready` job；重校验相对路径、大小和 SHA-256；复用私有同卷
  staging + fsync/`link(2)` 原子拒绝覆盖；发布后核对目标 SHA 才删除本次系统暂存源/chunks，
  job 保留供状态查询。
- 冲突/失败保留源和 job，状态写回 job；App 状态只返回 status/message/received，不返回路径、
  UID 或他人信息。重试只把 failed/conflict 置回 ready；同名仍冲突时原文件不变。
- 清理只限系统 staging/chunks/jobs：App 在 `upload_ttl_seconds`（默认 86400）后清理当前用户
  未完成上传；发布器清理超过 `job_ttl_hours` 的 `uploading` job。绝不删除用户原文件。
- 旧 `Library Uploads` 保持原定时发布仅作过渡：新 App 不依赖它；先盘点/排空/停止旧 timer，
  确认无待发布和非空目录后才可经批准退休；不自动删除非空目录、结果或用户文件。回退停用新
  App/恢复旧配置，保留旧目录和公共文件；不自动删除已发布文件。

## 4. 未通过/依赖阻断

1. **真实浏览器未执行**：本 worker 环境没有 `chromium`/`chromium-browser`/`google-chrome`/
   `firefox`/`node`/`npm` 可执行文件（命令 `command -v ...` 无输出）。因此页面 JS 点击上传、
   真实图形浏览器进度/重试、Files 注入链接的浏览器行为未声称通过；已用真实登录 cookie+CSRF
   的 HTTP 会话覆盖应用路由和 API，并在页面 HTML 检查应用根/导航。
2. 真实 Nextcloud 容器（`ra-app`/UID 99）的 `staging_root` 与发布器共享权限、实际 OCC 路径
   和 rewrite URL 未现场执行；隔离为本地临时卷/本地用户。
3. App 生产组 ID 使用 `student_group` 配置（默认 provider 1 的 `sha256("1_0_/lab-students")`）；
   隔离测试设置 `lab-students`，未读现场组。管理员组固定配置。
4. OIDC 会话登录未在本轮 App 测试中走真实 Keycloak（隔离用本地账号）；真实 OIDC 登录由统筹
   按现有 Nextcloud 身份流程验收。
5. 旧 `Library Uploads` timer/数据未停、未排空、未删除；App 未在真实 Nextcloud 安装启用。
6. 应用前端 JS 的下载/目录导航/上传进度交互没有浏览器实测；静态 JS/PHP 语法检查通过，HTTP
   API 路径通过；Files 插件事件监听已改为 `getApp()==='files'`，仍需真实 Files 页面确认。

APP 安装、配置项、发布器配置示例、过渡/回退步骤已写入
`deploy/platform/nextcloud/library/README.md`。
