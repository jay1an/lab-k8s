# W4 R45：中文门户实验室网盘入口

日期：2026-12-14。源码 **`03a56e00`**。

## 入口

- 新增“实验室网盘”导航（资料与网盘）与总览卡片，均指向已验证的
  `https://cloud.lab.apple1ab.site/`；
- 使用同一实验室账号，不提供第二套账号/密码，不转发 token；
- 环境变量可关闭或覆盖：`VITE_CLOUD_DRIVE_ENABLED=disabled`、
  `VITE_CLOUD_DRIVE_URL=...`（仅允许 HTTPS）；
- 原有个人磁盘、Coder 工作区、模板入口保留，不替换个人盘入口。

## 信息区分

- 网盘个人文件：Nextcloud，使用同一实验室账号；
- 工作区个人盘：`/home/<用户名>`，用于代码/数据，停止或重启工作区后保留；
- `/datasets`、`/models` 是工作区只读公共资源，不是个人上传目录；
- 公共资料上传、毕业论文提交/归档入口在后端开放前不显示，也不承诺已上线；
- 指南同步这段区分说明。

## 验证

- `r45-cloud.test.tsx`：普通成员入口与区别文案、管理员入口与管理导航、配置关闭后
  原个人盘/工作区入口保持；
- 浏览器（Chromium 133.0.6943.0，合成 fixture）：
  - 成员入口 + 键盘 focus PASS；
  - 管理员入口 + 审批导航 PASS；
  - 390px 移动端网盘/个人磁盘可见 PASS；
  - 390px 指南 PASS；
- 全部 **173 passed / 17 skipped**；typecheck 0；生产构建通过。
- 新域名生产构建：`dist/assets/index-C1eoZBZx.js`（400.21 kB）、
  `index-CbXY928s.css`（29.23 kB），bundle 检查通过，无演示数据/dev token/fixture；
  `ref=03a56e0017ed`，`dirty=true` 仅因保留旧 QA 未跟踪测试。

## 边界

公共资料页面（上传、论文归档）未启用、未新增地址；不部署、不改 W1/W2、不操作真实
账号或背景服务。真实 Nextcloud 登录/共享权限由现场统筹验收。
