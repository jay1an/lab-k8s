# R46 第五轮使用验收

2026-12-17。中央 b61654a8 临时叠加 W4 877e6466..bd18ea90 的 lab_papers 增量（源码 e2e90c92）。未合入，未发布。未触及实际账号、NAS 和集群。

Nextcloud 34、SQLite、Chromium、合成账号。仅将 second.py 截图输出移到临时实例之外，31 PASS、退出 0，UI 单测、diff --check 通过。桌面 1366×880 通过文件按钮上传、保留备注、送审、导师退回、学生读到[具体意见](evidence/r46-ux-05/desktop-returned.png)、补交、确认、搜索、管理员下载台账。390×844 模拟触屏通过新建、返回列表、上传和[送审](evidence/r46-ux-05/mobile-review.png)，未测物理手机。手机送审后停留在历史底部，建议让用户直接看到结果。历史中 import、complete 仍未翻译。

W4 新测试拦截了 DAV，并删去部分旧断言。中央另起隔离实例，仅允许同源访问。两篇草稿切换时确认提示出现，备注正确保留且没有串稿。实际点击导入 Documents/import-personal.txt 和 datasets/existing.txt 成功，缺说明时提交被拒。

## 阻止合流的问题

1. 在上述有两份论文材料的草稿 A 补齐说明。仅在测试浏览器通过 Playwright route('**/files/init', r => r.abort('failed')) 模拟断网。用文件选择器加入图3重要附件.txt。[提示上传失败](evidence/r46-ux-05/failed.png)，可重试。
2. 切到空白草稿 B，.lp-uploads 仍显示 A 的同名失败项及重试。没有发现已保存文件跨论文写入。
3. 回到 A，未重试也未放弃该附件。正常点击[提交审核后已进入待审核](evidence/r46-ux-05/result.png)。新开[导师详情](evidence/r46-ux-05/teacher.png)为待审核，正文不含该附件名。未批准这份不完整的测试稿。
4. workspace.js 中 state.uploads 共用，uploadEntries 在循环内逐项登记，提交不检查本地待传或失败项。V2Controller 能拒绝已登记未完成的上传，初始化前断网时服务端没有上传记录。请 [W4 修复](../coordination/workers/r46-papers-06/W4.md)。
