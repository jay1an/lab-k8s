# W4 R45 网盘过渡期文案与开关一致性

日期：2026-12-14。源码 **`4ca83339`**，沿用 `be44f4a3` 的开关与入口，不改整体 UI。

## 默认（公共库新页面开关关闭）

旧 Library Uploads 仍运行，因此不再写“公共数据集/模型尚未开放”：

- “我的文件”继续指向 `https://cloud.lab.apple1ab.site/`；
- 导航“公共数据集/公共模型”和总览/指南的浏览入口指向“我的文件”；
- 有权限的同学可：
  - 在网盘根目录 `datasets`、`models` 浏览；
  - 上传到 `Library Uploads/datasets` 或 `Library Uploads/models`；
  - 回执在 `Library Uploads/results`；
- 提醒“上传即公开共享，论文请勿放入”；
- 无法访问时不承诺权限，以网盘实际授权为准。

## 新开关开启

- `VITE_CLOUD_LIBRARY_ENABLED=enabled`：只介绍公共数据集/模型页面内的
  “上传资料”，不再出现旧 `Library Uploads` 指引；发布后工作区只读、同名保留原件；
- `VITE_CLOUD_PAPERS_ENABLED=enabled`：论文归档包括毕业论文及已发表期刊/会议等
  小论文，可按篇提交；学生只看自己的，教师确认归档；不进入公共库；
- 论文开关关闭时明确“尚未接入，当前不能通过门户提交或确认”，不暗示可提交；
- 网盘总开关关闭时仍隐藏整个“资料与网盘”区，保留工作区个人盘与 Coder 入口；
- 已移除“不提供死链”“门户不猜测 Nextcloud 身份”“无需再次登录”等开发/绝对化文案；
- 未引回旧 `/library` 页面。

## 验证

最短复跑：

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint/web/lab-portal
export PATH=/home/jay1an/coder/tools/bin:$PATH
npm run test -- src/tests/r45-cloud.test.tsx
npm run typecheck
VITE_CODER_ACCESS_URL=https://coder.lab.apple1ab.site \
VITE_CODER_APP_HOSTNAME=*.apps.lab.apple1ab.site \
VITE_IDP_RUNTIME_CONFIG=true \
VITE_IDP_TRUSTED_ISSUER=https://idp.lab.apple1ab.site/realms/lab-candidate \
  npm run build
```

结果：

- 目标测试 **6/6**；全部 **173 passed / 17 skipped**；typecheck 0；
- 默认构建通过：`index-CXllkjYC.js`（401.32 kB）、`index-CbXY928s.css`；
- 双开关开启构建通过：`index-BnUC8AFu.js`（401.32 kB）、同 CSS；
- 两者 bundle 检查通过、无 fixture/dev token；`ref=4ca833390467`，`dirty=true` 仅因
  保留旧 QA 未跟踪测试；
- Chromium 133.0.6943.0（合成 fixture）：
  - 默认：旧浏览/上传/回执指引、无死链、键盘 focus、管理导航、390px 移动端 PASS；
  - 双开关开启：三个新入口精确 href、键盘、指南无旧路径、管理导航、移动端 PASS。

## 未联调与边界

- W4 未登录真实 Nextcloud；新公共库/论文应用的实际权限、上传、发布和确认由
  W1/W2 完成后统筹验收再按开关启用。
- 默认仍保留实际“我的文件”入口与旧上传路径说明；未部署、未改其他工作树或现场。
