# W4 R45：公共库直达默认开启与论文年份说明

日期：2026-12-15。工作树 `w4-round6-joint`；源码 **`55e1bfb5`**。

## 开关与入口

- 公共库直达 **默认开启**；`VITE_CLOUD_LIBRARY_ENABLED=disabled` 显式关闭；
- 关闭直达：导航/总览只提示在“我的文件”内浏览有权限的目录，不提供新库直链，
  不再出现旧 `Library Uploads`、上传位置或 `results`；
- 开启直达：
  - 公共数据集：`/apps/lab_library/datasets`
  - 公共模型：`/apps/lab_library/models`
  - 文案说明点“上传资料”、上传后自动发布、同名冲突拒绝覆盖、工作区只读、
    公共库不放论文；权限以网盘实际授权为准，并非所有账号可访问。
- 论文归档开关 `VITE_CLOUD_PAPERS_ENABLED` 仍默认关闭：
  - 关闭：尚未接入，当前不能提交/确认，论文不要放入公共数据集或公共模型；
  - 开启：仅用于已发表的小论文，按篇提交并选择发表年份；学生只看本人提交，
    教师按年管理和确认；不进入公共库，不宣称已完成最终归档。
- 已彻底删除 `Library Uploads`、`results`、毕业论文、期刊、会议、回执等文案与测试断言；
- 保留网盘总开关、工作区个人盘区分、原个人盘/Coder 入口。

## 验证

目标测试与类型：

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint/web/lab-portal
export PATH=/home/jay1an/coder/tools/bin:$PATH
npm run test -- src/tests/r45-cloud.test.tsx
npm run typecheck
```

- 目标测试 **7/7**；全部 **174 passed / 17 skipped**；typecheck 0。

覆盖：默认直达、显式关闭、双开、总关闭、论文与公共库独立、导航/总览/指南一致、
无旧路径/毕业等分类、链接无 token、键盘可聚焦。浏览器（Chromium 133.0.6943.0）：
默认直达与旧词消失 PASS；关闭直达仅浏览+论文按年份 PASS；管理员导航与 390px 移动端 PASS。

生产构建（沿用新域名参数）：

```bash
VITE_CODER_ACCESS_URL=https://coder.lab.apple1ab.site \
VITE_CODER_APP_HOSTNAME=*.apps.lab.apple1ab.site \
VITE_IDP_RUNTIME_CONFIG=true \
VITE_IDP_TRUSTED_ISSUER=https://idp.lab.apple1ab.site/realms/lab-candidate \
  npm run build
```

- 默认：`index-Buyzij6i.js`（400.84 kB）通过；
- 显式关闭公共库：`index-DTXg7SOu.js` 通过；
- 论文开启：`index-B3LMH6mq.js` 通过；
- 均 `ref=55e1bfb5d159`、`dirty=true` 仅因保留旧 QA 未跟踪测试；
  bundle 检查通过，无 fixture/dev token。

## 边界

未登录真实 Nextcloud、未部署、未发布、未访问现场账号；公共库/论文实际权限与上传确认
由统筹现场验收。教师等无公共库权限的账号不获承诺。
