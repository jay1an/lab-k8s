# 论文归档应用

学生在 [Nextcloud](https://cloud.lab.apple1ab.site/apps/user_oidc/login/1?redirectUrl=%2Fapps%2Flab_papers%2F) 准备正文、数据和代码。导师审核具体修订，归档服务在 NAS 按年保存。学生操作见[送审指南](../../../../../docs/STUDENT.md)。这里记录维护时容易混淆的边界。

## 从一个请求读起

[页面控制器](lib/Controller/PageController.php) 选择页面或历史入口。[工作台模板](templates/workspace.php) 加载 [入口](js/r46/workspace.js) 和 [样式](css/r46/workspace.css)。在 [路由表](appinfo/routes.php) 搜索 `v2#` 后面的方法名即可定位后端。目录名 r45、r46 沿用旧路径，当前部署版本看[版本清单](../../../../../scripts/operations/r71/versions.py)。

| 想修改的内容 | 先读 | 约束 |
| --- | --- | --- |
| 草稿、保存、撤回、送审 | [草稿](js/r46/draft.js) · [修订](js/r46/revisions.js) · [V2Controller](lib/Controller/V2Controller.php) | 写入须在同一论文锁下重新加载并核对当前修订 |
| 发表状态和年份 | [论文信息](lib/Workflow/PaperMetadata.php) · [编号](lib/Workflow/ArchiveNumber.php) | 仅已发表的有效日期决定发表年份。草稿可晚些补日期，退回未发表状态后保存会清空日期。归档编号按首次通过审核时的 UTC+8 年份生成，修订沿用原编号 |
| 署名与学术身份 | [账号目录](lib/Identity/Directory.php) · [开户](../../../../../scripts/operations/r77/README.md) | 草稿允许暂缺作者。送审时重读本人和导师的身份，`@账号` 与称呼不能用于签名。补录只影响后续身份快照 |
| 核对材料与送审 | [混合文件分类](js/r46/classification.js) · [分类与确认](js/r46/submission.js) · [材料录入](js/r46/materials.js) | 正文必传。没有原始数据或实验代码时，逐项写明原因 |
| 审核、改派与撤回 | [决策窗口](js/r46/review.js) · [核对结果](js/r46/decisions.js) · [审核](lib/Controller/ReviewsPapers.php) | 只提交确认窗口打开时的修订。409 后重新核对，不能自动套用到新版 |
| 个人列表、搜索、详情与回执 | [ReadsPapers](lib/Controller/ReadsPapers.php) | 展示和导出取有效状态，归档需要当前版本和清单对应的回执 |
| 分片上传与续传 | [队列](js/r46/uploads.js) · [传输](js/r46/transfer.js) · [上传接口](lib/Controller/ManagesUploads.php) · [进度记录](lib/Workflow/UploadStore.php) · [分片数据](lib/Workflow/UploadBody.php) | 仅原作者在可编辑版本续传。跨浏览器需重新选择原文件并核对已接收的内容 |
| PDF 预览 | [预览窗口](js/r46/preview.js) · [阅读器配置](js/r46/pdfreader.js) | Nextcloud 的 `files_pdfviewer` 在同源窗口中读取当前账号有权下载的原件。升级阅读器时用学生和导师账号核对翻页、关闭和原件字节。其它格式只提供下载 |
| 目录、导入与下载 | [网盘选择](js/r46/dav.js) · [导入](js/r46/imports.js) · [ManagesMaterials](lib/Controller/ManagesMaterials.php) · [路径](lib/Workflow/MaterialPaths.php) | 附件正文按 `fileId` 存放，显示路径随目录一起修改，不能覆盖同名文件或直接删除非空目录 |
| 毕业与回执 | [毕业检查](lib/Workflow/GraduationGate.php) · [有效状态](lib/Workflow/ArchiveState.php) · [回执核验](lib/Workflow/ArchiveEvidence.php) | 送审和未完成归档会拦截毕业。不得替学生撤回、审批或改写回执 |
| 绑定、改派、退回、通过与新版本 | [ReviewsPapers](lib/Controller/ReviewsPapers.php)、[账号目录](lib/Identity/Directory.php) | 审核以当前有效关系、具体导师和被审版本为准。创建新版本前先保存完整快照 |
| 单篇 ZIP、台账、导出任务 | [导出](lib/Controller/ExportsPapers.php) · [文件核验](lib/Workflow/PaperPackage.php) · [异步任务](lib/Workflow/ExportJobs.php) | 只导出指定范围。下载前核对版本和原始内容。管理员任务文件保留七天 |
| 接收、核验、重试 | [NAS 接收器](../../../../platform/nextcloud/paper_archive/README.md) | 以论文编号、版本、文件清单和回执核对，避免重复入库 |

这些 PHP trait 组合到同一控制器内，共用当前请求、用户、配置和锁。不要单独实例化。接口由 Nextcloud 登录保护，学生、导师与管理员的具体权限由各操作检查。改动路由时同步检查 PHP 属性、请求方法和路径参数。

## 追踪一次送审

- `version` 是归档版本，`revision` 用于识别并发修改。上传材料也会增加修订。浏览器里的 `runOwnFileMutation` 和 `tryReconcileOwn` 核对自己发出的操作，不能用新读到的修订号替用户批准过期页面。
- 草稿 `draft` 或退回 `returned` 可编辑。送审后是 `review`。导师作决定之前，学生可以撤回到草稿。改派后原导师不再拥有该次审核权。导师通过后，原版本只读。
- 保存退回稿保留 `returned`，仍计入毕业检查。只有学生本人能在退回后明确结束，沿用 `withdraw` 接口，传 `intent=finish`、`version` 和 `revision`。有未完成上传时拒绝结束。成功后变为 `draft`，保留材料和历史，增加 `finish` 记录。未传意图时只允许从 `review` 撤回。
- [退回对照](lib/Workflow/ReviewChanges.php)按字段和材料类别保存摘要。复审时只给当前审核人返回变动项目，由[意见区](js/r46/feedback.js)展示。旧记录缺少对照或与最近一次退回修订不符时返回 `null`。不得据此宣称材料未变。
- [等待更新](js/r46/activity.js)仅在可见的待审列表或有待处理论文的个人列表每 20 秒核对一次。切回窗口或恢复网络也会核对。精简列表沿用相同权限，未变化时不重绘，编辑中保留原修订和输入。
- `X-Lab-Paper-Operation` 标记单次决策。服务端将最近一项决策标记与对应修订一起保存。回复丢失后，页面只用同一标记读取详情核对。已退回的导师只得到本人操作确认，不能再读草稿。状态变化时重新核对，不能自动重发。操作标记和对照摘要不进历史快照或导出文件。
- [编号](lib/Workflow/ArchiveNumber.php)按首次审核通过的本地年份分配，同一论文的版本沿用原编号。中断后允许跳号。损坏、缺失或落后的序号记录可能使审批暂停，不能按文件数量重置。
- [交接](lib/Workflow/ArchiveHandoff.php)先在隐藏目录准备清单和材料，再[持久保存决定](lib/Workflow/RecordFile.php)，最后原子改名让接收器看到。`queued` 表示审核决定已保存。`publication_pending` 表示材料尚未交出。核实后点“重试归档”可沿用原决定。`queue_conflict` 表示旧版已交出材料但没有对应审核记录，需要管理员核对。不要修改状态 JSON、重造 `READY` 或手工移动归档文件。
- `effectiveState` 核验当前版本回执或失败记录，前台、毕业检查和导出采用相同结论。独立备份需要单独的验证记录。
- 已归档后，补材料应[创建新版本](lib/Workflow/VersionSnapshot.php)。历史文件和元数据都成功保存后才推进版本号。如果提示未能完整保存，先核对材料是否能读取和 NAS 剩余空间。已有历史目录要保留，先排查上一次写入结果。
- 学生在 `wizardMaterialsNode` 选择材料位置。`materialDestination` 负责类别和子目录，`editMaterial` 负责移动、重命名与删除。上传位置属于当前草稿。附件不会发布到实验室公共库。

## 上传与缓存

在默认正文位置选择多种类别的本地文件时，先显示分类建议，确认后才上传。指定目录、文件夹结构和续传位置保持不变。单个文件改分类沿用移动接口，核对原路径并拒绝覆盖同名目标。

新上传把已确认的前缀放在一个分片文件内。只按已持久化的进度续传，重复请求须与已有字节相同。旧版的多分片上传可以继续完成。导入、改名、提交和审核共用同一套路径规则，防止接收时才发现同名目录或与归档清单重名。

[资源版本](lib/WorkspaceAssets.php)取工作台 CSS 和所有 JS 模块的内容摘要。改动任意模块，入口和其余模块会一起更新。不要去掉模块地址的查询参数。发布前在有本地 Git 历史的工作树运行 `python3 -IBu scripts/review/cloud_transition.py`，它在临时实例中验证旧版上传、浏览器缓存、切换及回退和旧接收器。

## 如何验证

在仓库根目录执行下方命令，依赖准备见[本地验证](../../../../../scripts/review/README.md)。

```bash
python3 -IBu scripts/review/check.py --only cloud --nextcloud --browser
python3 -IBu scripts/review/check.py --only paper-roles
```

[角色验证](tests/r46_ui/real-ui.cjs)使用另一个独立实例。[双端操作](tests/r46_ui/handoff.cjs)覆盖意见保留、失联核对、并发撤回、复审和结束送审。按顺序建立一组草稿，复用这些记录验证撤回、退回补交、批准、管理员改派和陈旧页面冲突。`paper-layout.json` 保存两种角色、两种主题和五种宽度的字段位置。不得把测试指向线上实例。

[路由检查](../../../../../scripts/review/r71/paper_routes.php) 无须安装 Nextcloud。[临时实例](../../../../../scripts/review/local/paper_flow.py) 用五个合成身份测试权限、版本竞争、缺件恢复、导出和回执。[浏览器测试](../../../../../scripts/review/local/papers.cjs) 覆盖窄屏、深色和桌面。真实网盘的检查只读。部署与回退见[运维入口](../../../../../scripts/operations/README.md)。
