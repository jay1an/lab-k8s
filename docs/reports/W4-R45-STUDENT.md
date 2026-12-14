# W4 R45：新成员首次创建与就绪判断

日期：2026-12-12。起点 `30dd72a`；独立增量 **`601122f` + `efb863d`**。

## 1. 统一 CPU 创建条件

新增 `cpuCreationBlocker(me, pool)`，总览“CPU 池”和申请页“CPU 工作区”共用：

- 账号信息未加载；
- 账号停用；
- CPU 池未开放；
- 当前等级仍需审批；
- 个人盘未配置/配置中/失败/容量未配置。

未满足时：

- 不渲染“创建工作区”链接，避免跳到注定失败的 `/templates`；
- 显示具体原因和“查看个人磁盘”下一步；
- 已就绪的 basic 仍显示 `/templates` 创建入口；
- 浏览模板、查看已有工作区、连接功能不受影响。

申请页总说明改为“基础 GPU 额度可直接使用，额外卡数需按等级申请审批”。

## 2. 指南按实际按钮指路

- 使用“实验室账号（学校统一身份）”；校外需开通并连接校内 VPN；
- 总览按钮对应“CPU 池”卡片，申请页对应“CPU 工作区”；
- 个人盘未配置/配置中/失败时按页面提示去个人磁盘或联系管理员，不反复创建；
- 保留停止后个人文件保留、额度实际停止后释放、临时 GPU/备份边界。

## 3. 回归覆盖

`r45-readiness.test.tsx`：

- 未配置、配置中、失败、停用、池关闭、需审批；
- basic 就绪允许；
- 从 blocker 到恢复后重新出现创建入口。

中央检查 `scripts/review/r45/check.sh portal efb863d`：

- review-r45 4/4、guide 1/1、r26-pool 6/6，共 **11/11 通过**。

本地：**160 passed / 17 skipped**；类型 0；生产构建通过。

## 4. 边界

- 未启用公共资料入口；未合入其他分支、未发布、未接触现场。
- 出网权限、临时卡自动停止、备份完成均未作超出当前后端能力的承诺。
- 无截图（浏览器隧道未重建）；未部署。

## 第四次复审补修（`d7bca93`）

- 申请页“工作区类型”选择器：
  - 未就绪成员的“CPU 工作区”选项禁用；
  - `onChange` 不再直接 `assign(/templates)`；异常情况下只进入 CPU 直达页；
- 直达 `?pool=cpu`：
  - 共用 `cpuCreationBlocker`；
  - 未就绪显示“暂时无法创建 CPU 工作区”、具体原因、“查看个人磁盘”和“查看已有工作区”；
  - 不显示“创建工作区”/`/templates` 创建入口；
  - 就绪 basic 保持原成功页；
- 指南首次登录保留“实验室账号”和“校内 VPN”，移除“学校统一身份”；
- 新增 `r45-cpu-entry.test.tsx` 三个用例，覆盖选择器禁用、未就绪直达、就绪直达；
- 全部 **163 passed / 17 skipped**；类型 0；生产构建通过；
- 中央 `check.sh portal d7bca93`：review-r45 6 项 + guide 1 项 + r26-pool 6 项，
  **13/13 通过**。

## 第六次复审：个人磁盘路由（`f5be7186`）

- 总览 CPU 卡、申请页 CPU 卡、`?pool=cpu` 直达提示的“查看个人磁盘”全部改为
  门户 `<Link to="/storage">`，保留 basename `/lab`、返回历史与预览身份；
- 删除 `submit()` 内误插入的重复“未就绪”区块；
- 目标测试逐一点击并验证实际进入 `/lab/storage` 页面；
- `/templates` 与 `/workspaces` 仍交官方 Coder，不改门户路径；
- 保留实验室账号/VPN 指南原文，不带入资料库、不改视觉。

验证：

- Chromium 133.0.6943.0 中央浏览器脚本：
  - disk `/` → `/lab/storage` PASS；
  - disk `requests/new` → `/lab/storage` PASS；
  - disk `requests/new?pool=cpu` → `/lab/storage` PASS；
  - 键盘跳过 CPU 后进入标准 GPU；就绪夹具刷新后两处创建到拦截的 `/templates`；
  - basic 键盘、指南、运行/停止夹具、连接面板、reload PASS。
- 中央 `check.sh portal f5be7186`：5 个文件、**18/18 通过**；
- 本地 **163 passed / 17 skipped**；typecheck 0；生产构建检查通过。
