# R46 论文归档第一次合流检查 · 2026-12-16

**验收未通过，保留现网 R45。** 四组提交在 765b86cb 的临时索引可无冲突组合。没有将产品增量提交中央或部署。未操作生产账号、NAS 或集群。使用隔离 Nextcloud 34、SQLite、本地组、合成附件和 Chromium，不代表生产 OIDC 或物理备份验收。

| 负责方 | 源码 / 报告 | 中央复跑 |
|---|---|---|
| W1 | 2abf57e3 / 2e6ff2ae | unittest 7 项通过，额外两项审计对照失败 |
| W2 | 3fb37a34 / 4e01e8c0 | run.sh 通过，但它替换 Directory 和 workspace 并手工写回执 |
| W3 | 1ddd4b46 / 3f93af87 | r46_identity/run.sh 通过，临时账号姓名和绑定实测可用 |
| W4 | b7a6ff80 / 593e3e67 | 静态 UI 检查、门户 7+2 项测试及 typecheck 通过，真实浏览器有阻塞 |

## 可复现的阻塞

在中央执行 `bash scripts/review/r46/reproduce.sh`。脚本只重现上述固定版本，退出成功表示复现流程执行完。使用临时索引与临时实例，源码与测试借用现有本地缓存。控制组只在测试实例中改派生记录。各 worker 必须替换为自己的新版本再验证。

1. **权限。** W2 V2Controller::hasAccess 在 canReview 拒绝之后仍返回 true，reviewAccess 只比较 UID。绑定后导师可读 student1 的未提交草稿。移除导师组，原会话 /me 已显示 teacher=false，GET 论文详情仍 200。代码检查另见旧 PageController::file 对教师组放行所有旧附件。修复需覆盖列表、详情、文件和状态变更。W3 未配置管理员组时还会把公共库管理员当成论文管理员，应显式指定。
2. **录入与下载。** Chromium 未注入模拟数据。学生已绑定导师，真实表单填标题、使用已有作者及导师后返回 201，记录却没有导师且作者数组长度为 0。W4 传 advisor 和字符串，W2 读 advisorUid 和数组。另用正确字段经 API 成功上传，W4 的 /files/download 返回 404，后端 /download 返回 200，字节一致。portal_link 已在临时实例启用，论文页未找到返回门户的链接或文字。需复核折叠菜单和移动端。
3. **师生管理。** 管理员 /directory 返回 200 空数组，正确字段直接 /assign 成功。W2 未调用 W3 的 people，W4 传 student/advisors 与后端不匹配。复核时以管理员在页面能搜索、分配和撤销为准。
4. **回执与修订。** 走真实 W2 队列，W1 archived=1、failed=0，W2 仍返回 queued。只将测试回执 archivedAt 从带微秒 +00:00 规范化为同时间整秒 Z，刷新显示 archived。此时 actions 仍为空，revise 返回 409。合同允许已归档论文后续补录，不能只接受 returned。
5. **完整性。** W1 临时样例中改动回执 totalBytes 后 verify_archive 仍 ok=True；现有归档缺少 manifests 派生清单时返回 checked=0,ok=True。巡检和依赖该检查的备份不能据此判定正常。

## 后续接口与验收

- W3 增加 directoryPage(adminUid,limit,cursor,query) 返回 {items,total,nextCursor}，每项为平铺 profile 与 advisors 人员简表数组，供 W2 GET /directory 和 W4 使用。W2 /me.capabilities 返回 create、review、manage、directory、export。POST /assign 传 studentUid、advisorUids 数组和 reason。创建、保存传 advisorUid 和 authors 数组，改派传 advisorUid、revision、reason。GET /papers/{id}/download?fileId=... 统一下载。
- W1 沿用现有 UTC ISO 时间，W2 兼容带微秒和偏移以及整秒 Z。失败记录按 failures/<paperId>/v<version>.json 只读接入，摘要与身份一致才能反映到页面。显式 v2_enabled 开关默认关闭，隔离验收主动启用。
- 代码检查另见浏览器整文件 arrayBuffer、PHP 拼接全部分片，批量导出立即记录 done 但没有可下载资料包，审批缺事务内版本复核。均需实测通过再发布。未做真实超大文件、独立备份和异机恢复验收。
- [W1](../coordination/workers/r46-papers-02/W1.md)、[W2](../coordination/workers/r46-papers-02/W2.md)、[W3](../coordination/workers/r46-papers-02/W3.md)、[W4](../coordination/workers/r46-papers-02/W4.md) 可并行修复。保留各原树，下一轮叠加新提交复测。
