# 原W3 R32：workspace-status在默认交互终端可直接使用

沿用原W3会话、工作树和分支，不新worker/子agent，不自动联系其它会话。先读中央`docs/reports/COORDINATOR-R32-TERMINAL-PATH.md`，当前中央b5f1b89，正式模板69d92772，R31主链已上线。本项无前置依赖，现在可单独开始；W1/W2/W4/W5暂无任务。统筹负责定向验收，本轮不重跑W5/旧矩阵/全SHA。

## 已证实的唯一问题

当前用户r22b在默认终端运行workspace-status报command not found。文件/tmp/coder-bin/workspace-status已实际安装、0755、UID31012，可直接运行。Agent初始PATH有/tmp/coder-bin，且metadata和非交互SSH已通过；当前bash是login shell，镜像/etc/profile重置PATH，丢掉临时工具及/opt/node/bin、/opt/jupyterlab/bin路径。仅在Pod entrypoint再export同一PATH无法修复login shell后续重置。

## 当前实例不可动

用户自行运行的workspace f3b80609-5828-4b28-9511-20cc3bf20536、Pod UID5e56f3ae-ab99-42df-adcf-f699c86158c2，在t4-02、8CPU/16Gi/0GPU，当前版本最新、Home100Gi。NAS已挂/datasets与/models且只读，不是挂/nas。不能沿用上轮0运行或认为用户没更新模板；不修改/重启/进入真实工作区，不碰用户profile/文件、数据库、Secret、集群、NAS、镜像缓存或网关，不root/部署/导入/下载。

## 交付范围

只改你负责的模板/启动环境及相关脚本，给出通用的命令可发现性修复。默认bash登录交互终端、非登录shell/SSH、IDE终端都应能找到workspace-status，并保持镜像原有Node/Python等路径。不得给每个用户人工修PATH，也不能清空/覆盖已有用户配置或永久强行替换其PATH；如采用托管初始化片段，需幂等、不重写用户内容，并处理同owner多个工作区共用RWX Home的并发。

优先复用现有镜像和工具，只修已定位入口；不得为了规避登录行为禁用只读根或引入sudo/特权。若确有镜像变更依赖，不擅改W1目录/新开worker，列出必要原因和最小交接，统筹另行安排。不要返工采样算法、Policy/Runtime/Portal、NAS或磁盘容量。

## 必须测试实际shell行为

在自己临时目录/合成Home复现/etc/profile登录PATH重置后，实际执行command -v workspace-status和工具JSON；不能只搜索模板有export PATH或重复非交互SSH测试。覆盖默认login交互、non-login、IDE常用入口；保留已有自定义profile/路径及幂等/并发所需最少目标。使用现有离线依赖，不运行真实用户的启动脚本，不读其配置内容。

源码及报告`docs/reports/W3-R32.md`提交本地，列ref、实际shell用例、原始失败如何关闭、新旧工作区生效方式与是否需要用户择时更新模板。没有真实浏览器/生产写入就明确未测，不假称当前用户终端已自动修好。小轮不推远端。
