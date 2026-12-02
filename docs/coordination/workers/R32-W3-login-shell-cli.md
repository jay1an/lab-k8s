# 原W3 R32（修订版）：终端入口与W1监控工具接线

用户尚未转发旧“仅修PATH”任务，本文件替代旧版。沿用原会话、工作树/分支，不新worker/子agent，不自动联系其它会话。先读中央/home/jay1an/coder/development/docs/coordination/R32-WORKSPACE-MONITOR.md和COORDINATOR-R32-TERMINAL-PATH报告。
可与原W1同时开始：先做PATH/入口壳测试，最终安装和端到端验收等W1实际成品。W2/W4暂无任务，W5在统筹合流后再本轮短验，不重跑旧矩阵/全SHA。

## 当前实例不可动

用户B的f3b80609/build e212f7da、Pod UID5e56f3ae在t4-02 Running，8CPU/16Gi/0GPU，正式模板69d92772最新。NAS在/datasets和/models，Home100Gi。不得沿旧0运行或说用户没更新模板；不进入/修改/重启真实Pod，不碰用户profile/文件、数据库/Secret/集群/NAS/镜像缓存/网关，不root/部署/导入/下载。

## 修复范围

/tmp/coder-bin/workspace-status已安装0755可运行，Agent PATH包含该目录及镜像/opt路径，但默认bash-login的/etc/profile重置PATH。仅给entrypoint重复export无法解决。用户还要求htop式进程/GPU界面，原W1在canonical工具目录做成品，机器JSON保持兼容，TTY默认TUI、text为正常多行。
只改你负责的模板/启动环境及必要脚本/测试：

- 登录交互bash、非登录SSH和IDE终端都能直接找到工具，保镜像原Node/Python路径，不逐用户手工修PATH，不覆盖/清空既有用户配置；托管初始化若涉及共享Home需幂等并发安全。
- 安装W1实际成品的全部文件；若拆模块按清单处理。保Agent metadata显式--format json，不进入TUI/ANSI/等待输入，不改API/Portal。
- 默认镜像Python3.13.5，要核对实际登录终端的解释器与依赖，不只测宿主。优先复用镜像，不放宽只读根/Root/hostPID。确需镜像变更则交最小依赖说明，统筹决定是否复用W1扩范围，不擅改其目录/新开worker。

## 必须实跑

临时合成Home复现/etc/profile重置后，实际验证login/nonlogin/IDE常用入口command -v及真正工具行为。W1未交付前可用壳测试开发，最终必须换真实CLI做PTY：TTY交互/退出恢复、多行text、非TTY/metadata JSON无控制符。不只搜索export或重复SSH；保自定义profile/镜像路径，幂等并发只做所需目标。
报告新旧工作区生效方式、是否需要用户择时更新模板；不假称当前用户终端已自动修好。源码与docs/reports/W3-R32.md本地提交，列ref、实际shell/PTY结果、等待W1部分，小轮不push。
