# 第十三轮网盘复审

2026-12-15。中央本地验收，无现场变更。

- W4 55e1bfb5、183e14c4 的增量合入 c1696c2d。保留中央已有指南和接口差异。定向测试 7/7，中央生产构建及类型检查通过。检查默认 JS 包包含两个公共库直链和上传说明，旧个人上传路径与毕业论文说明均消失。论文入口默认关闭。门户未发布。
- W2 f83c16c4、fdcfbb40 的正常流程通过。中央在 W2 树复跑 cloud-paper-web.py、lab_papers_http_test.py、browser_lab_papers.py，三项均退出 0。覆盖跨年同名、选中年份交付、其他学生隔离、撤权、取走后不重复交付和 Chromium 年份筛选。
- 新增 cloud-paper-web.py --recovery。构造 2024 年待确认记录的接收目录，仅放匹配清单，实际附件缺失。确认返回 recovery missing 200 QUEUED_FOR_WATCHER，预期 PENDING 且 HTTP 409/503。第一例即失败，后两例尚待复测。根因是此前就存在的恢复分支仅比对清单 files。正常发布分支有复制后摘要检查。
- W2 暂缓合入，后续从 30643b42 起合入累积差异。仅需 [W2 修复](../coordination/workers/r45-cloud-14/W2.md)。现场归档服务接收格式、最终不可变归档回执仍未验证，不开放论文入口。
