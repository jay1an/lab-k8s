# R47 第二轮验收与工作区故障

2026-12-18。中央 af2e3a20 叠加 W4 eedc58f5..31049c52 的 lab_papers 差异。提交 d4924c2e 已合入五个文件，逐项与验收目录比对一致。门户清理已于 b4ef5f23 合入。未发布 R47。

## 联调

临时 Nextcloud、SQLite、合成学生和导师、中文版字体、Chromium，开启学生深色主题，运行 scripts/review/r46/second.py，R46_ROUND=3、R46_AUDIT=1。31 PASS，退出 0。原双标签页复现已转为回归。乙保存后，甲页旧标题送审遇到冲突，导师未收到。甲重新加载并确认后导师收到乙修改的标题。过期编辑、第二步保存、附件变化、改派、忙碌期间操作和零导师及同名均通过。另含文件夹、网盘导入、中断恢复、退回补交、审核归档、导出及 101 MiB 摘要。合流后重新通过静态契约和门户 9 项测试。未在真实 NAS 写样本，未测试真机键盘。

[桌面](evidence/r47-review-02/r47-02-dark-desktop-basic.png) · [分组上传](evidence/r47-review-02/r47-02-upload-light.png) · [手机第一步](evidence/r47-review-02/r47-02-light-mobile-basic.png) · [手机上传](evidence/r47-review-02/r47-02-dark-mobile-upload.png) · [手机确认](evidence/r47-review-02/r47-02-dark-mobile-confirm.png) · [短屏](evidence/r47-review-02/r47-02-light-mobile-confirm-short.png)。长清单需在正文区滚动。短屏仍能操作页脚。

## 工作区 503

用户请求编号 4672a2f3-876e-4afd-843e-4bcdf0af9bc1。Policy 日志未携带该编号，08:13–08:14 UTC 有四次 workspace list failed，均为 Coder 拒绝服务凭据。使用现有 Policy Secret 检查 users/me 和 workspaces，均返回 401。上次 Secret 更新在 12 月 10 日 11:04 UTC，符合七天有效期耗尽。

09:42 UTC 运行 deploy/coder-candidate/platform/r14/rotate_coder_read.py 标准维护流程。只读权限 workspace:read、template:read、user:read 保持不变。Policy 滚动完成，两个内部查询均恢复 200。通过 .206 正式 HTTPS 网关及 Keycloak 登录 r22b 和 r22a，打开 /lab/workspaces，真实请求 /api/v2/lab/platform/workspaces 均返回 200，各 11 和 2 条记录。未启动工作区。新凭据按七天计算约 12 月 25 日 17:42 新加坡时间到期。
