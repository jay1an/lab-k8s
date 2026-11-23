# control kubectl 卡住：API 主机名未绕过代理

2026-11-23，统筹只读实查。kubectl endpoint是 `https://lab-k8s-api:6443`，解析10.0.0.179；shell HTTP(S)_PROXY指向10.0.0.180:7890，NO_PROXY含私网CIDR但缺该主机名。原请求失败EOF；仅在命令环境中追加NO_PROXY/no_proxy=原值,lab-k8s-api后readyz立即ok。去掉命令级代理亦正常，三节点均Ready（含02/10.0.0.110）。未重启任何服务、修改kubeconfig或永久代理配置，未读取/输出凭据。

用户当前终端补NO_PROXY/no_proxy即可。IP私网例外不能代替这次主机名例外，下载代理仍保留。02的旧不可达结论已过时，可补其只读磁盘探针，不再重跑01。

W1-R18 a665fc4维护方案已读，尚未批准执行；涉及ext4特性/重挂载的步骤不能因kubectl恢复就执行。先保持配额维护/安装暂停，所有worker无新增任务。
