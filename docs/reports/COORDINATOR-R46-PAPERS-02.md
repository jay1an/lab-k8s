# R46 第二次隔离联调 · 2026-12-16

**未通过正式合流验收。** 279bbfe3 与以下四组增量在独立索引无冲突组合。未修改中央产品、现网、NAS 或用户文件。四组实际提交如下。

| 模块 | 源码 / 报告 | 结果 |
|---|---|---|
| W1 | 361658d8 / 9eca448a | 8 项通过。改回执字节数及移走清单均被识别，真实 W2 队列被正确接收 |
| W3 | da11195b / 977de1d5 | 独立测试及 HTTP 目录、师生关系、导师撤权通过 |
| W2 | 07dc4c89 / e70e11a9 | 独立脚本通过，联合检查仍有下述失败 |
| W4 | 9d7df1c1 / dcf1286d | 门户 9 项测试、类型检查和 review 构建通过；真实新建与下载通过，学生送审等字段仍不一致 |

## 复验方式

在中央运行 `bash scripts/review/r46/second.sh`。默认组合上表报告版本。可设置 W2_REF 和 W4_REF 为对应本地提交号复测。脚本在临时索引和独立 Nextcloud 34 使用本地 SQLite 账号、真实 W1/W2/W3/W4 代码及 Chromium。脚本返回非零并列出 FAIL 时须逐条核对。浏览器用例验证建档、作者和导师、菜单注册与文件上传下载。缺项和导入的两个旧请求只是复现原 UI 参数的诊断，不要求后端接受缺少 nodeId 或 missingReasons 的请求，前端修复必须另测真实交互。

中央复跑原 W4 run.sh 时，组合后的新版默认关闭导致 workspace page failed。仅在临时实例设 v2_enabled=true，导航注册、固定 303 返回门户及 Chromium 用例通过。未逐个点击折叠菜单；截图环境中文缺字体，尚不能确认中文视觉效果。门户在无 Git 导出目录补齐 contracts 和 PORTAL_SOURCE_REF 后通过 review 构建，非生产构建。未测试真实生产 OIDC、NFS 宕机及独立备份。

## 已通过和失败的对照

- 学生绑定导师，草稿教师读取 403；撤销师生绑定读取 403；恢复绑定、送审和审批后，W1 接收一篇，带微秒及偏移的原始回执被识别为 archived。导师撤权后仍对同一份已归档记录测试，详情 403。学生修订返回 draft、版本 2。上一轮权限、回执与修订问题已部分闭环。
- 新的权限问题。撤销学生组后个人列表仍有论文，保存元数据被拒绝，但初始化文件上传未被拒绝。解除绑定后管理员向未绑定的原导师改派返回 200。没有观察到该导师恢复读取权限。W3 已提供 canAssignAdvisor，W2 尚未调用。
- 101 个 1 MiB 分片使用不同字节值。逐片 offset 全部正确，complete 返回 409 checksum_mismatch。分片以至少八位数字命名，glob 默认字符串顺序不能保证九位数偏移在八位数之后。
- 模拟页面参数 source/path 导入返回 400 node_required。仅上传论文材料后，把“数据和代码不适用”按页面写入 notes，送审 400 missing_reasons_required。同样说明放到 missingReasons 后送审 200。UI 仍有“已发表的小论文”旧限制文案。
- 管理员可下载 XLSX 台账。任务查询返回 state=done 和 downloadUrl，页面轮询 progress.status，既不会停止也没有给出链接。当前批量按钮只生成台账，尚未实现选中档案的资料包导出。

## W2 与 W4 统一约定

沿用上轮接口。notes 与 missingReasons 分开，后者为非空原因数组，项如“数据：理论研究未采集数据”“代码：纯理论推导”。已授权文件导入每个文件传 nodeId 和目标相对 path。批量 POST /exports 传 type=ledger|audit|files|bundle，筛选条件随请求传递，指定版本时传 items 数组，元素为 paperId、version。返回和查询统一使用 id、state（queued/running/done/failed）、count、processed、downloadUrl，失败说明字段 message。链接只限本站授权端点。已完成导出必须提供有效文件。单篇 ZIP 沿用 GET /export?paperId=...。仅在隔离环境显式开启 v2。

[W2](../coordination/workers/r46-papers-03/W2.md) 和 [W4](../coordination/workers/r46-papers-03/W4.md) 并行。W1、W3 固定当前版本，无需重复派工。
