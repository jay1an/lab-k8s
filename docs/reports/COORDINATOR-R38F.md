# R38F · 现有 T4 镜像可发布，控制节点更新包就绪

中央产品版本 `32eeee0`，含 W2 `9bf2a2a`、`1c46633`、`9512363`。隔离数据库定向用例 17/17。R38D 复现用的真实 T4 镜像引用在精确允许清单下发布成功，成员可读取模板、环境参数和批准型号。未批准离线镜像与浮动引用的拒绝测试、受控仓库、纯 GPU 申请与历史授权回归均通过。日志在 `target/review-r38-coordinator/r38f-policy-db.log`。

`target/prepare-r38-release/` 中的 Policy 和 Portal 镜像从现网同版本基础层离线构建，门户为正式构建，未使用替身数据。导入器已完成本机预检。部署对象的镜像和 Policy 允许清单补丁通过 Kubernetes 服务端试算。两服务现在均运行在 `lab-control-01`。现场只读刷新确认四张 T4、可用四张，型号选择器已验证。

标准 GPU 模板预览包和变量已准备。沿用 R37 现有两个试点账号、个人盘、公共存储映射与现网已缓存的 GPU 工作区镜像。CPU 当前活动入口沿用，标准 GPU 复用 `lab-gpu-t4` 模板；高级 GPU 保持无设备、无可启动配置。三类模板的官方 Coder 导入和参数参见 [R38D 记录](COORDINATOR-R38D.md)。

下一步由操作员在控制节点导入两个控制服务镜像。

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-r38-release/tools/import_control.py --execute
```

导入成功后，在现场发布窗口升级 Policy 至 schema 29、登记精确的现有缓存镜像，复核标准模板预览与成员目录，再更新门户。通过一名既有试点成员完成申请、审批、门户选择、真实单卡启动和回收，另查 CPU 入口、个人盘、无卡高级入口。导入与发布为两步，截至本报告控制服务、模板、环境目录和工作区仍为预检时的现场版本。
