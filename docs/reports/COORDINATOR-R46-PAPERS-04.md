# R46 第四轮合流与使用验收

2026-12-16。功能已合流，日常使用验收未通过。线上仍是 R45。未更改集群、数据库、NAS 或登录配置。

## 已验证范围

中央 70a6ddd7 上整合 W1 2bf7cf97、W2 86b45fbe、W3 977de1d5、W4 877e6466 的产品增量，核对 64 个文件，提交 07847b69。归档、旧工作流、门户各 9 项及 W2 两项测试通过，门户类型检查与构建通过。分页核对 106/106。先组合测试，再在 22ac29d2 运行 `bash scripts/review/r46/accept.sh`，退出 0，31 项 PASS，覆盖归档失败恢复、撤权、改派、101 MiB 摘要等。复跑使用已提交的 HEAD 和中央本地 QA 工具。

## 以三种身份实际操作

在隔离 Nextcloud 34、SQLite、Chromium 使用虚构账号。浏览器仅访问临时回环实例。下方截图是原始页面。文件注入用于模拟选好文件，未证明鼠标能打开被裁掉的文件选择控件。

1. [学生草稿](evidence/r46-ux-04/draft.png)。创建准备投稿的论文，写备注后选择文件，上传完成后输入框变空。1366×880 下，Nextcloud 的 #content 使用 overflow-y clip，可见高度 822，内容高度 2672。鼠标滚轮下滚 1250 前后提交按钮 y 均为 1672，正常点击超时。原 real-ui.cjs 第 54、60、68、74 行直接调用 DOM click，绕开可见性检查。
2. 仅为继续排查，在临时页面给应用根设置可滚动高度，正常点击送审。[导师首页](evidence/r46-ux-04/teacher-home.png)默认显示空的个人列表。[待审核](evidence/r46-ux-04/review.png)可退回，冻结材料仍有添加、重命名和删除入口。没有证据表明能越权写入。
3. 导师填写“请补充图 3 对应的原始实验数据。”后，学生刷新打开[退回详情](evidence/r46-ux-04/returned.png)，整个应用正文都找不到意见，历史显示 [object Object] 和 return。[手机 390×844](evidence/r46-ux-04/mobile.png)首屏几乎全是说明和筛选。V2Controller 已提供 history[].reason、actor 和 notifications[].message，界面读取了不同字段。
4. 临时恢复滚动后重新提交、导师确认，隔离接收器本轮成功 1、失败 0。重新打开页面后，学生和管理员能看到 LAB-2026-0001。[学生归档详情](evidence/r46-ux-04/student-archive.png)仍显示 unverified 和上传控件。独立备份未验证。导师档案库显示 0，需区分权限与空结果，不扩大可见范围。学生搜索框连续键入 abc 两次均只留下 a，renderList 重建整个页面。
5. 证据仅支持隔离流程。临时样式未写入产品。现场 OIDC、真实 NAS 和备份仍需上线前单独验证。下一步由 [W4](../coordination/workers/r46-papers-05/W4.md) 修复，再用原样页面完整走一遍。
