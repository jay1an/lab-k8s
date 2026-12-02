# R32：NAS路径说明与登录终端PATH缺口

2026-12-02，新加坡时间。用户已自行更新并启动r22b的harlequin-caribou-9；统筹本次仅只读检查，未修改Pod、个人文件/启动配置、镜像、模板、配额或服务，未重启实例。

## 新现场基线

- workspace f3b80609-5828-4b28-9511-20cc3bf20536，build e212f7da-54a0-48a0-a5d7-66cb0795e8e2；模板69d92772为当前active，outdated=false。
- Pod coder-f3b80609-5828-4b28-9511-20cc3bf20536-64bfcc74df-4gtxp，UID 5e56f3ae-ab99-42df-adcf-f699c86158c2，在lab-t4-02 Running，Agent connected/ready。不能继续沿用上轮0运行基线。
- requests/limits为8vCPU/16Gi，GPU0。本人实际/usage为fresh，CPU上限8、内存上限17179869184、gpus_status=none；本人盘pv为pvc-3315c31e-da01-4736-b7e2-90bdcc37c45f，当前100Gi。

## NAS已挂载，进入容器内的挂载点

来源192.168.1.201:/nas/datasets在Pod里挂为/datasets，models挂为/models，均只读。`cd /nas/datasets`或`cd 192.168.1.201:/nas/datasets`不是容器内路径，应直接`cd /datasets`或`cd /models`。
df显示NAS约32TB是共享文件系统容量，不是个人盘配额。个人盘用`df -h "$HOME"`查看；/home/dev是同一个个人卷的兼容挂载，实际Home仍/home/r22b。

## 工具已安装，但登录shell重置PATH

- /tmp/coder-bin/workspace-status实际存在，10188字节、0755、UID/GID31012:31012，可执行；不是旧模板、未安装或文件权限错误。
- Agent初始PATH确实含/tmp/coder-bin及镜像/opt/node/bin、/opt/jupyterlab/bin。
- 当前bash进程带login标志，/etc/profile对普通用户重设PATH为/usr/local/bin:/usr/bin:/bin:/usr/local/games:/usr/games；当前Home没有补回这些路径的profile文件。
- 所以R31的非交互SSH `workspace-status`通过，实际bash登录终端仍command not found。此前只覆盖SSH/metadata的验收不足以证明交互终端；本次明确补该入口，不重做已通过NAS、配额或采样算法。

本次实际调用/tmp/coder-bin/workspace-status --format json成功，owner/workspace关联与8CPU/16Gi/0GPU、/home/r22b一致，Pod UID保持。用户当前终端可直接运行完整路径，或仅给当前终端export PATH="/tmp/coder-bin:$PATH"；不要求用户修改个人配置或重启。

## 唯一派工

原W3 R32终端可发现性修复，无前置依赖，不新worker；见workers/R32-W3-login-shell-cli.md。只做模板/启动环境通用修复和登录/非登录/IDE入口定向验收，不逐用户手工补PATH，不覆盖个人配置。其它worker暂无任务，统筹验实际入口后再准备必要更新，不自动重启当前Pod。

证据在ignored target/review-r32-cli/{pod-before.json,path-readonly.json,actual-template-usage.json,direct-cli.json}。只采集相关路径设置与选定进程PATH，没有输出完整进程环境或token，未读取个人文件内容。小轮本地提交，不重复推远端；GitHub产品保存点仍17fc6b1，main不变。

## 用户追加：改为原W1+W3

用户未转发旧提示词，现要求htop式进程/占用、分配GPU显示和可读输出。只读实测默认命令exit0且只有1行JSON；render_text使用真实换行，之前推荐命令遗漏--format text，不是已证实的转义错误。当前可以完整路径加--format text临时看多行，交互版尚未实现。
默认解释器Python3.13.5、curses模块可发现但未验完整导入/PTY，当前CPU镜像无htop/nvidia-smi、仍0GPU；不能把此当作真实GPU正例。证据default-output.json和ui-prerequisites.json在原target/review-r32-cli。
新共同方案R32-WORKSPACE-MONITOR.md：W1做终端TUI/进程/GPU/文本，W3先PATH、最后消费W1实际工具。两份可同时发，最终W3等W1，W2/W4不动，W5合流后再短验。原W3提示词已原位替换；不新开worker、不触用户运行实例，小轮仅本地提交。
