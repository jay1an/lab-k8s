# 中文门户

学生和管理员共用这套 React 页面。入口是 `/lab/`，数据分别来自 Lab API、资源观测服务和官方 Coder。论文在 Nextcloud 办理，门户只提供跳转。使用方法见[学生指南](../../docs/STUDENT.md)。

## 先在本地打开

在仓库根目录执行。依赖、临时登录和启动条件见[本地验证](../../scripts/review/README.md)。

```bash
python3 -IBu scripts/review/r5-cross-service.py --serve --port 4186
```

看到 `REVIEW_PORTAL_READY` 后打开 [学生预览](http://127.0.0.1:4186/lab/?token=member)。另用一个浏览器配置文件打开[管理员预览](http://127.0.0.1:4186/lab/?token=admin)。两个临时身份只在本机可用。修改后端或前端构建产物后重启预览。

[环境目录](src/pages/EnvironmentsPage.tsx)按模板、版本和环境匹配[官方镜像实测清单](src/lib/workspace_components.json)。发布模板或镜像时按[刷新说明](../../scripts/operations/workspace_components/README.md)更新清单。项目依赖只在当前账号的标签页中暂存，生成的是供用户执行的命令。没有把清单写入工作区任务、地址或浏览器持久存储。

门户和后端共同读取[工作区模板定义](../../services/lab-policy/internal/model/workspace_templates.json)。单机可用卡数来自服务端实时观测，旧接口省略该字段时最多使用一张，明确返回未知时暂不创建。目标机器由 Coder 的模板版本核对。独立训练使用[训练硬件配置](../../contracts/training-hardware.md)。

[共享输入](shared-inputs.json)限定本地预览可读取的仓库外层文件。修改清单或[接口索引](../../contracts/portal-apis.json)时核对[容器构建目录](../../deploy/lab-portal-candidate/Dockerfile.dockerignore)。在仓库根执行 `node scripts/review/local/portal-inputs.mjs` 可验证构建和打包都能识别未提交的共享改动。

## 先找用户正在做的事

| 场景 | 从页面跟到请求 |
| --- | --- |
| 登录、导航、账号变化 | [启动](src/main.tsx) → [路由](src/App.tsx) → [页面框架](src/components/AppShell.tsx) · [门户上下文](src/portal/PortalProvider.tsx) · [会话刷新](src/portal/usePortalSession.ts) · [退出登录](src/portal/usePortalLogout.ts) |
| 双卡训练和运行环境 | [选卡](src/components/TrainingHardware.tsx) · [兼容性和余量](src/lib/trainingHardware.ts) · [示例](../../services/lab-runtime/internal/training/examples/train_ddp.py) · [硬件契约](../../contracts/training-hardware.md) · [交互回归](src/tests/r72-hardware.test.tsx) |
| 第一次跑单卡训练 | [指南](src/pages/GuidePage.tsx)按需载入 [train.py](../../services/lab-runtime/internal/training/examples/train.py)，复制与下载共用同一份源文件。网盘方式还会核对任务和存储两处授权。见[浏览器下载检查](../../scripts/review/r71/guide.cjs) |
| 资源模板 | [管理](src/pages/admin/ResourceTemplates.tsx) · [套用预览](src/pages/admin/TemplateAssignment.tsx) · [版本校验](src/api/resourceTemplates.ts) |
| GPU 模拟积分 | [用量估算](src/components/CreditEstimate.tsx) · [月度明细](src/components/CreditHistory.tsx) · [单位换算](src/lib/gpuCredits.ts) · [账单核对](src/api/credits.ts) |
| 管理员 GPU 用量 | [权限与刷新](src/pages/admin/AdminGPUPage.tsx) · [实况](src/pages/admin/GPUClusterPanel.tsx) · [月报](src/pages/admin/GPUCreditsPanel.tsx) · [账号列表](src/pages/admin/GPUCreditRoster.tsx) · [统计与过期处理](src/lib/adminGPU.ts) |
| 管理员 GPU 历史 | [时段与刷新](src/pages/admin/GPUHistoryPage.tsx) · [图表](src/pages/admin/GPUTrendChart.tsx) · [持续低负载](src/pages/admin/GPUUsageList.tsx) · [数据核对](src/api/gpuHistory.ts) · [页面检查](src/tests/gpu-history.test.tsx) |
| 学生权限与毕业 | [开通选项](src/pages/admin/StudentFields.tsx) · [保存和停用](src/pages/admin/StudentServices.tsx) · [回执校验](src/api/studentServices.ts) |
| 管理员新建账号、重置密码 | [表单](src/pages/admin/MemberDialog.tsx) · [成员状态](src/pages/admin/useMembers.ts) · [接口](src/api/members.ts) |
| 学生等开通、管理员开通 | [概览](src/pages/OverviewPage.tsx) · [开通面板](src/pages/admin/StudentSetupPanel.tsx) → [开通接口](src/api/studentSetup.ts) |
| 选择工作区环境 | [新建](src/pages/WorkspaceCreatePage.tsx) → [环境目录和链接](src/lib/workspace_catalog.ts) · [默认、手选与失效处理](src/lib/workspace_selection.ts) |
| 从申请或个人盘返回创建页 | [页面范围](src/App.tsx) → [临时表单](src/portal/WorkspaceDraft.tsx) · [待审批入口](src/components/WorkspaceApplication.tsx) · [本人申请](src/hooks/usePendingRequest.ts) |
| 创建、连接、停止工作区 | [列表](src/pages/WorkspacesPage.tsx) · [单机余量和账号额度](src/lib/workspace_capacity.ts) · [模板与型号](src/lib/workspaceHardware.ts) · [工作区操作](src/api/coderWorkspaces.ts) · [Coder 同源会话](src/api/coderSession.ts) |
| 额度申请和资源 | [可用范围](src/lib/pool_access.ts) · [新申请](src/pages/NewRequestPage.tsx) · [资源页](src/pages/ResourcesPage.tsx) |
| 工作区加卡和单次训练 | [表单入口](src/pages/NewRequestPage.tsx) · [区分用途](src/lib/applications.ts) · [扩额上限](src/hooks/useExtraCapacity.ts) · [输入校验和提交参数](src/lib/requestInput.ts) · [重复提交](src/hooks/useSubmitApplication.ts) |
| 审批与使用 | [总览待办](src/pages/OverviewRequests.tsx) · [审批](src/pages/admin/AdminApprovalsPage.tsx) · [批准结果](src/pages/RequestDetailPage.tsx) · [兼容配置](src/lib/trainingOffer.ts) · [训练授权](src/lib/trainingCapacity.ts) |
| 训练项目、输入和提交 | [任务页](src/pages/TrainingPage.tsx) → [表单](src/components/TrainingForm.tsx) · [文件选择](src/components/TrainingFiles.tsx) → [切换项目和保留手填内容](src/lib/trainingSelection.ts) → [路径与命令校验](src/lib/trainingInput.ts) → [提交与单次授权复核](src/hooks/useTrainingSubmission.ts) → [任务接口](src/api/training.ts) |
| 某次训练的进度和结果 | [详情与取消](src/hooks/useTrainingJob.ts) · [跨页面进度](src/portal/TrainingProgress.tsx) · [结果](src/components/TrainingOutput.tsx) · [可选提醒](src/components/TaskAlerts.tsx) |
| 个人盘与网盘 | [个人磁盘](src/pages/StoragePage.tsx) · [工作区上传与下载](src/components/WorkspaceTransfer.tsx) · [用量和文件索引提醒](src/components/PersonalDiskUsage.tsx) · [访问范围](src/portal/StorageAccess.tsx) · [各页共用的目录规则](src/lib/storageAccess.ts) · [键盘和手机导航验收](../../scripts/review/local/browser/navigation.cjs) · [网盘地址](src/lib/cloudDrive.ts) · [选择来源与回填](src/lib/trainingPicker.ts) · [实机验收](../../scripts/review/r76/browser.cjs) |

## 修改请求和演示页面

[演示入口](src/api/fixtures.ts)给每个角色各建一份内存数据。[角色样例](src/api/preview/state.ts)和[成员样例](src/api/preview/roster.ts)提供起始状态。按业务修改[账号](src/api/preview/accounts.ts)、[审批](src/api/preview/approvals.ts)、[镜像](src/api/preview/images.ts)或[工作区](src/api/preview/workspaces.ts)。个人页和管理页读取同一组授权，按查看人、用途和当前时间筛选。用[审批示例测试](src/tests/previewApprovals.test.ts)核对部分批准、本人回避、到期与撤销。

演示数据随刷新重建，各个标签页之间不共享审批结果。要验证一次审批能否真正改变另一个账号的权限，运行上面的双账号临时环境。线上以 Policy 的实际校验为准。

[门户接口](src/api/client.ts)通过[统一的请求处理](src/api/transport.ts)发送。普通请求最多等 45 秒，镜像分块给 5 分钟，均涵盖正文读取。写入自动带本次会话的校验信息。服务返回对象才交给页面继续判断，响应中的任务编号、所属用户和操作状态仍需在业务层核对。[Coder 工作区操作](src/api/coderSession.ts)按上游协议单独处理无正文的成功响应。

- 网盘两个同步目录都未开通时，个人磁盘和指南共用 [WorkspaceTransfer](src/components/WorkspaceTransfer.tsx)。优先连接已运行的 JupyterLab 或 VS Code，复用[工作区链接校验](src/lib/safeLink.ts)。无法连接时只给导航入口，不自动启动工作区。用[浏览器用例](../../scripts/review/local/browser/transfer.cjs)核对权限和入口。
- 写入回执丢失时先查状态。不要自动再提交。以[个人盘备份](src/hooks/useHomeBackup.ts)为例，同一页面、同一账号、同一份任务记录上由用户重试时沿用请求号。
- 修改接口时一起核对服务端、[契约](../../contracts/)和调用页面。生成的类型无法在运行时确认响应。新环境接口在[环境类型](src/api/environments.ts)、正式客户端和[演示实现](src/api/previewEnvironments.ts)中一起维护。演示页面不能回退到真实网络。
- [请求异常测试](src/tests/portal-transport.test.ts)检查断流、超时和取消。[环境申请测试](src/tests/image-request-flow.test.tsx)保留真实请求代码，用本地响应验证表单、会话和请求次数。

[登录测试](src/tests/portal-session.test.tsx)覆盖并发刷新、身份变化、授权失效和半途退出。收到身份过期或本机其他标签的退出通知后，只有完整的页面导航才能重新建立会话。先确认 Coder 退出，再去统一登录完成退出。两步之间失败时重试未完成的步骤。改动后运行[双标签检查](../../scripts/review/local/browser/logout.cjs)，用本地构建和模拟响应核对重试与回跳。实际的 Nextcloud 会话需单独验证。

## 修改交互时的约定

- 学生页优先展示下一步操作。用实际授权和服务状态决定可用按钮。资源观测暂时不可读时保留工作区、文件和任务入口，不用 0 冒充未知容量。
- 环境选择用模板名和环境名一起识别。链接约束和手选值[分开计算](src/lib/workspace_selection.ts)，页面切换期间旧地址不能写回选项。路由测试使用[相同的切换行为](src/lib/router.ts)。点“刷新余量”保留型号和卡数，提交前再读单机余量。见[快速选择回归](src/tests/r53-workspace-create.test.tsx)和[断网浏览器验收](../../scripts/review/r71/workspace.cjs)。
- 资源申请按用途和资源池暂存，每位用户在当前申请页有[独立表单](src/portal/ApplicationDrafts.tsx)。卡数和时长的预览与提交共用同一份转换结果。待审申请只可用于预填参数，启动训练仍以当前账号额度或可用授权为准。浏览器联调用[独立数据库和审批场景](../../scripts/review/local/browser/approvals.cjs)。
- 创建页跳去申请或查看个人盘时，原参数只留在当前标签页的内存里。返回原历史记录或点“返回创建工作区”会取回表单，再读账号、余量和镜像目录。授权、可用数量和已提交状态不能从草稿恢复。换账号、重载页面或离开这组路由后丢弃草稿。
- [可见性刷新](src/lib/visibleRefresh.ts)处理前后台切换。轮询失败时降低频率，离开页面或切换账号时丢弃旧结果。提交结果不确定时复用原请求标识。
- [项目草稿和示例](src/portal/TaskDraft.tsx)分别保留请求编号，仅在当前标签页内存中有效。确认框打开时和点提交时都要核对项目、授权及环境。取消回执丢失先刷新详情。已收尾的任务不能被较早的响应改回运行中。见[浏览器验收](../../scripts/review/local/browser/task-actions.cjs)。工作区链接由 [trainingEntry.ts](src/lib/trainingEntry.ts) 解析，普通表单和链接共用[输入校验](src/lib/trainingInput.ts)。[目录选择](src/lib/trainingPicker.ts)只接收对应账号当前这次选择的结果。
- 页面私有样式放在 `src/pages/` 相邻文件。公共样式由 [styles.css](src/styles.css) 按层叠顺序引入[九个文件](src/styles/)。改布局要检查最窄 320 像素、中等宽度和桌面，同时检查深浅色、长名称和触屏操作。

## 验证改动

```bash
python3 -IBu scripts/review/check.py --only portal --browser
python3 -IBu scripts/review/check.py --only portal http --browser
```

[组件测试](src/tests/)覆盖界面和错误处理。[Vitest 配置](vite.config.ts)使用合成工作区地址，在发布终端里运行测试也不会继承构建时的 Coder 域名。集成测试由临时服务传入独立地址。`http` 使用临时数据库和真实 API 实现。正式发布还需要[发布工具](../../scripts/operations/r71/portal.py)对候选资源做比较，保留旧页面引用的资源，再核对正式入口。详情见[值班手册](../../docs/operations/RUNBOOK.md)。

[早期 R5 至 R8 的说明](README-R5-R8.md)只用于追溯。
