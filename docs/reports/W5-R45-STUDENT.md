# W5 R45：学生首次使用入口验收

2026-12-14。固定产品 **`75b7cbfddd782f94192437b7a5a7ebb46b24acf6`**（中央 `f0df90c`）。
只读源码/合成身份；未切换中央分支、未改产品、未访问现场、未创建真实工作区。

## 1. 固定版目标检查

```bash
cd /home/jay1an/coder/development
scripts/review/r45/check.sh portal 75b7cbf
# source 75b7cbf…
# 5 files, 16 tests passed
```

覆盖：

- `review-r45.test.tsx`：basic/onboarding 在 `/`、`/requests/new` 的 CPU 卡和选择器；
  basic 有 `创建工作区 → /templates`，onboarding 显示“工作区启动被阻止”且无创建链接；
- `r45-cpu-entry.test.tsx`：
  - onboarding 直达 `?pool=cpu` 显示“暂时无法创建 CPU 工作区”，提供
    `查看个人磁盘 → /storage`，不出现模板创建链接；
  - basic 直达显示“CPU 池无需审批”，提供 `/lab/workspaces`；
- `r45-readiness.test.tsx`：未配置/配置中/失败/停用/池关闭原因；就绪后重新出现
  `创建工作区 → /templates`；
- `guide.test.tsx`：中文指南含登录/个人盘/创建/终端/停止；
- `r26-pool` 回归通过。

固定源码 `tsc --noEmit` 通过（临时 archive，无产品修改）。

## 2. 材料/路径核对

- 从 `/lab/?mode=fixture&persona=onboarding`、`/lab/requests/new?...` 和
  `/lab/requests/new?pool=cpu...` 的组件测试路径均不会发出创建请求；未就绪页提供
  `/storage` 个人磁盘入口。
- basic 总览/选择器进入 `/templates`；官方 Coder 交接链接由页面生成，未点击到现场。
- 刷新恢复就绪通过 `r45-readiness` rerender 模拟；未在真实浏览器做刷新/返回。
- 未覆盖：真实键盘操作/焦点、浏览器返回、已有工作区连接/停止/再次进入、GPU 申请
  入口未禁用、资料库隐藏、外跳拦截的真实浏览器行为。

## 3. 实际浏览器

**本机没有可用 Chromium/Chrome/Playwright/Puppeteer**，无法执行真实浏览器路径；上述结果
是 jsdom/Vitest 组件测试，不是浏览器验收。因此无法记录浏览器版本、实际 URL 导航或截图。

## 4. 结论

固定 `75b7cbf` 的本地 16 项学生入口回归和类型检查通过，未就绪成员不会进入创建、就绪后
可进入 `/templates`、个人磁盘链接正确。但“实际浏览器路径”未执行，且键盘/刷新/返回、
已有工作区停止再进入、GPU 入口与资料库隐藏未覆盖；**不能据此进入发布预检**。需在用户
浏览器窗口用同一 fixed 版本复跑上述路径并保存脱敏证据，再决定发布预检。

## 证据/复跑

- 脚本：`scripts/review/r45/check.sh portal 75b7cbf`
- 固定源码临时 archive + 中央 `node_modules`；临时目录已清理。
- 测试输出：16/16；`npm run typecheck` 0。
