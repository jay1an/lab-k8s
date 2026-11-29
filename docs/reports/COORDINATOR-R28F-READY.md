# R28F通过，helper单文件更新包待用户终端安装

2026-11-29，新加坡时间。已读W2 987fdb3/32f9ac8，合流至5416237（产品69b99f9）。
原三个helper目标独立通过；中央从合流源码缓存静态构建实际交付binary，黑盒10/10通过。
100ms总期限样例现在只发1次请求、约0.107s非零退出，无迟到成功JSON；原其它边界保持。
只做定向复测，没有旧平台/身份/NAS/全包SHA审计，所有worker暂无新任务。

## 更新包

`/home/jay1an/coder/development/target/prepare-helper-r28`：

- bin/lab-policy-helper：合流源码静态linux/amd64制品，未下载/重建镜像。
- before/：原helper、manifest、SHA256SUMS备份，未改变现网原文件。
- tools/helper_update.py：默认只读预检通过，仅原子替换一个binary、更新现有两份元数据中
  helper对应项；其它provider记录和全包sourceRef保持，componentUpdates记录此次组件来源。
- 保持现有root:root及0555等原模式，不递归改权限，不改用户卷、数据库、网关、网络或服务。
- 事务验证3/3：仅helper元数据变化/其它项保留；完整替换；helper写入后注入错误恢复所有原文件。
  测试使用普通UID自有临时文件，不是对真实pack注入故障。

实际pack路径来自lab-platform-runtime的local PV，Coder只读目录挂载到/opt/lab/runtime，
并非单文件subPath。helper由Terraform external每次执行，原子替换后下一次调用读取新版。
**不需重启Runtime、Coder或任何工作区**；原W2报告的Runtime重启建议不执行。

现已捕获当前20PVC/两运行Pod基线，尚未运行安装脚本execute。
更新既有helper校验项是维持现有pack格式一致性，没有重算或新增整包审计流程。

## 用户控制节点终端

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-helper-r28/tools/helper_update.py \
  --bundle /home/jay1an/coder/development/target/prepare-helper-r28 --execute
```

应helper_updated=true、services_restarted=false、workspaces_restarted=false。
需要sudo的原因仅是runtime-pack文件属于root且受保护，统筹不使用其它途径绕过终端权限。
收到后复核安装marker、同一已安装binary的回环行为、Coder目录挂载及现有工作区/卷状态；
不为验收触发新的stop/start。下一次用户自然停止/启动时观察等待机制，无需再分配worker。

所有现有数据、角色、配额、旧路由、.kube和未跟踪W5报告保留。现场仍旧helper，
blush/Jupyter此前已恢复且继续运行；不能将本报告当作单文件已安装。
