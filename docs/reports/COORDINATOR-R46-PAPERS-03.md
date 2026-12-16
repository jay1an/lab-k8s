# R46 第三轮隔离联调 · 2026-12-16

在 b098c3b2 的临时索引成功组合 W1 9eca448a、W3 977de1d5、W2 9270bc64（源码 1666ac8f）、W4 877e6466（源码 3bcbb14e），共 62 个文件。未正式合入中央产品或发布。现网保留 R45。

## 复现

中央执行 `bash scripts/review/r46/third.sh` 复跑上轮验收，退出 0。第二轮脚本把泛泛说明当作有效原因，曾因提交被拒后继续读取 revision 中止。第三轮保留该输入为拒绝测试，再分别填写具体原因，并补齐个人盘样例。执行 `R46_AUDIT=1 bash scripts/review/r46/third.sh`，21 项通过，9 项失败，退出 1。可设 W1_REF、W2_REF、W4_REF 指定本地提交复核。使用 Nextcloud 34、SQLite、本地角色、Chromium、临时队列和临时 W1 归档。无生产 OIDC、NAS 实机、异机恢复及生产发布操作。

- W1 8 项、旧流程 9 项、W3 身份、W2 API 和权限组合测试通过。门户 9 项、类型检查和 review 构建通过，构建使用无 Git 临时目录和 W4 指定版本号。
- 浏览器实测桌面及移动返回门户菜单、建档后作者与导师、上传下载、个人文件和公共库 DAV 导入、缺项原因提交、管理员台账下载。临时实例明确开启 v2，测试只验证固定门户跳转地址。
- 101 MiB 非重复分片摘要一致。撤销导师和学生权限、解除绑定后拒绝读取和改派通过。W1 接收实际队列，回执识别及修订通过。管理员导出 XLSX 和指定版本 ZIP，解压核对原始字节，学生下载受拒。资料包使用临时 worker，现网尚未安装。

## 三类待修问题

1. **年份及发表状态。** 一篇 Sample 发表日 2024-07-01，状态 published。查看 2024 年或导出该年台账时结果为 0，未限制年份的 XLSX 缺年份。筛选 planned 却包含此文。V2Controller 的 dto 未传出 year，filterItems 读取 year 且忽略 publicationStatus，exportRows 也读取 year。W4 按 publishedAt 的前四位过滤。年度检查不能接受前端与导出结果不一致。
2. **失败记录。** 仅在临时队列改动一份已审批的合成文件，W1 正确拒收，未发成功回执。实际失败记录的 manifestSha256 为 null，W2 严格匹配时不识别，页面仍为 queued，待审列表无此篇。额外试验中再次批准返回 200，revision 和状态不变。恢复原始测试字节并重新消费后为 archived。W1 须传递已核实的摘要；W2 也须统一有效状态与待审、操作判定。
3. **分页。** 将列表 limit 缩到 1 复测多条数据，返回 total 大于 1 却无 nextCursor。当前 W4 每次请求 100 条并等待 nextCursor，W2 仅识别 offset。超过首批的论文会从列表遗漏。

只需 [W1](../coordination/workers/r46-papers-04/W1.md) 和 [W2](../coordination/workers/r46-papers-04/W2.md) 并行修复。W3、W4 保持已测版本。后续使用组合提交复跑追加验收，再决定正式合流。
