# R48 保存草稿与审核前撤回验收

2026-12-18。中央 76a58ae6 叠加 W2 7116cfb7 和 W4 5390c612，合流 cf4442ed。运行文件与隔离验收目录逐一一致。未部署，线上仍为 R47。真实论文和 NAS 未操作。

## 结果

- 临时 Nextcloud 34、SQLite 和 Chromium，真实撤回路由、目录、应用和合成身份。scripts/review/r46/second.py 在 R46_ROUND=3 R46_AUDIT=1 下退出 0，31 项 PASS，浏览器通过。临时副本启用深色、另存截图，延长浏览器超时。保存失败重试、再次保存同稿、刷新恢复、上传未完成状态、撤回取消、撤回后附件与历史保留、移出导师待审、重提一次、改派后旧页面 409、批准后锁定均通过。101 MiB 摘要、导出和权限撤销回归通过。
- thesis/tests/r46_api/run.sh 退出 0，接口和历史兼容测试通过。合流去掉 W4 在没有后端时注入模拟实现的辅助函数，原断言依赖该函数，已改为检查实际 POST 路由与控制器。中央 node --test 的 ui.test.mjs 复测通过。
- 额外并发验证使用独立临时实例，PHP_CLI_SERVER_WORKERS=3。对两篇合成稿分别持有论文文件锁，交替先发撤回和批准，使用 /proc 核实两个不同 PHP 进程均已打开同一锁文件后释放。首次采集遇到瞬时文件描述符关闭，改为忽略已关闭描述符后完整重跑，退出 0。两次修订均只增加 1。

| 先获锁 | 撤回 | 批准 | 终态 | 新增 READY |
|---|---|---|---|---|
| 学生 | 200 | 409 | draft，导师再读 403 | 0 |
| 导师 | 409 | 200 | queued | 1 |

并发实测覆盖本机文件锁，未覆盖生产 NFS 跨主机争用。未在正式账号上保存、撤回或审批。

## 使用体验

[撤回确认](evidence/r48/r48-withdraw.png) · [手机深色撤回](evidence/r48/r48-withdraw-mobile-dark.png) · [上传状态](evidence/r48/r48-save-uploading.png) · [模拟断网](evidence/r48/r48-save-failed.png)。W4 补充的[草稿页](evidence/r48/r48-dark-mobile-basic.png)和[短屏确认](evidence/r48/r48-light-mobile-confirm-short.png)显示按钮可达。断网时错误与状态条重复，并带英文 Failed to fetch，建议后续合并为一句中文重试提示。审核通过后原件保持只读。
