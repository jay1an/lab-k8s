# R24G：界面交付已验收，合并发布包待终端执行

2026-11-27。原 W4 产品 70b8023、报告 2c5b7e4 已合入中央 36bbbe5/c298fef。
所有 worker 本轮关闭，不新增任务。当前尚未更新线上 Portal、Runtime 或 Coder 静态界面。

## 本轮验收

- 真实入口指向 index-BFe2MSiB.js；其实际共享参数组件包含“创建后固定”“可从链接预填”。
  98 个直接 HTML 资产引用齐全，发布包排除 source map。
- 三张桌面/窄屏截图已实际查看，位于 `/home/jay1an/coder/target/review-round24g/`。
  这是标有“演示模式”的候选截图，不是线上浏览器验收。
- worker 所称“干净目录”实际仍含旧资产。发布采用明确的新入口图；保留旧浏览器需要的
  旧 chunks，不再把旧 index-Cs7s5Jlh.js 重定向到新主模块。该旧文件与当前 HTTPS 返回逐字一致。
- Portal 上轮对比度、交互回归和正式构建已通过，本轮未改 Portal，不重复测试整套历史矩阵。
  常用 Coder 外框/参数/操作已中文化；设置、审计及部分弹窗仍有英文。
- 新增入口检查 7/7：非资产路由和访问限制保持、仅 GET/HEAD 静态路径、旧 overlay 异常拒绝、
  资产输入检查、正常切换、公开检查失败恢复、操作中断恢复。失败/中断用临时目录和 mock 验证，
  不冒充真实网关故障试验。实际受保护配置的 Caddy validate 在用户终端执行时完成。
- 当前官方 HTTPS 登录页 200，固定入口文件名符合发布映射。

## 一次终端操作

包：`/home/jay1an/coder/development/target/prepare-ui-r24`。
包含 Runtime 173.3 MiB、Portal 21.5 MiB 两个缓存构建镜像及 Coder 中文静态资产；无新增下载。
两镜像来自 42dd32a；此后对应 Runtime/Portal 产品目录无差异，无须重建。

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-ui-r24/tools/host_step.py \
  --bundle /home/jay1an/coder/development/target/prepare-ui-r24 --execute
```

该步骤导入两个镜像，安装静态资产，短暂重启候选网关；实际 API、OIDC、TLS、WebSocket
及源地址规则保持。配置验证/重启/公开入口检查失败时恢复原入口；不读取或复制私钥内容。
完成应输出 `host_updated=true`、`count=2`、`coder_ui_updated=true`、`services_updated=false`。

随后统筹运行 `deploy/coder-candidate/home-pilot-r22/operator/ui_release_r24.py publish`，
只更新 Runtime 和 Portal 的镜像。两目标真实 server dry-run 已过，基线保存 20 份 PVC
UID/spec 和两个运行工作区 Pod UID；发布前后复核。不改 Policy、个人文件、预算或用户 Pod。
发布完成再验证正常成员 API、公开新资产、两工作区连接及页面刷新效果。

## 已完成事项与边界

中文无 Scratch 的模板 e283bcd3-5c8e-4445-bac7-a6ee7b1b9101 已在上一轮启用，不重复发布。
Runtime 初始化工作目录修订尚待本包部署。此前 r22a 空 dev 目录权限修复及两实例共享读写已过，
不重跑修复或旧启停试验。两个运行实例继续旧模板；新磁盘用量指标仍须用户择时允许更新一个
工作区模板并重启后验证，不以普通确认自动重启。个人盘根目录长期权限收敛未在本轮完成。

证据：包内 `checks/{assets-prepared.json,current-entry.json,host-tests.log}`、`PLAN.json`。
`.kube/` 和未提交 W5 报告保持不动。
