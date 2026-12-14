# R45 目录内上传、论文归档和门户复审

2026-12-14。未部署新应用，旧 Library Uploads 继续运行，lab-library-r45.timer active。未改生产、NAS 或 Worker 工作树。以下应用测试使用真实隔离 Nextcloud 34.0.6 和合成账号。临时诊断副本仅用于确定修复方向。

## 公共库

W1 db0c7fa0。21 项单测通过，正式 app_integration_test.py 通过，含 100 MiB 字节核对、冲突、撤权、中断和过期清理。[中央 Chromium 测试](../../scripts/review/r45/cloud-library-browser.py) 点击上传，目录 PROPFIND 401，提交三步 200，状态 GET 412。临时副本补齐同源请求头后浏览器测试通过，207/200 且新文件可见。原交付暂不合入。[W1 任务](../coordination/workers/r45-cloud-10/W1.md)。

## 论文归档

W2 816d3c45。[中央 HTTP 验收](../../scripts/review/r45/cloud-paper-web.py) 用真实会话确认学生 OCS 200，页面 403。临时副本换用框架权限属性后暴露 getConfig 500，改用 IConfig 及 IURLGenerator 后，两篇同名期刊与毕业论文可提交，第二名学生看不到，教师只确认一篇，接收目录保留时重复确认不新增。但撤销学生组后旧会话仍显示提交，模拟 watcher 取走批次后再次确认会重复交付。原提交未通过，未接真实归档。[W2 任务](../coordination/workers/r45-cloud-10/W2.md)。

## 门户

W4 be44f4a3。按中央实际文件合入 2967e56a，保留中央 VPN 指南，未带入旧 library 分支。5 项入口测试、默认和双开关生产构建、类型及包检查通过。新入口默认关闭。默认文案把已上线公共库误称尚未开放，指南还含实现说明。修订后再发布。[W4 任务](../coordination/workers/r45-cloud-10/W4.md)。

三项可并行，W3 和 W5 无新增任务。
