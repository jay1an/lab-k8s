# R6 候选准备：现场基线与发布门槛

2026-11-14（新加坡时间），用户在R5本机集成通过后要求继续。统筹只读复核实际集群并准备本轮派工，没有执行root、集群写、部署、数据库恢复、Secret读取或入口切流。R5通过的源码为 `coordination-round5-integrated-v1`（`2b152d1`），R6派工输入为 `coordination-round6-v1`。

## 这次确实读到的现场

移除**查询子进程**的HTTP/HTTPS/ALL代理后，已有普通用户kubectl上下文可连通；默认继承代理的nodes查询超时。未修改全局代理或kubeconfig，不将管理员context理解成写入授权。

| 项目 | 只读结果 |
| --- | --- |
| 版本/架构 | 三节点均v1.36.6、amd64、Ready |
| 控制节点 | lab-control-01，role=management，CPU capacity12/allocatable11 |
| 计算节点 | lab-t4-01/02，role=compute，各CPU capacity28/allocatable27；各2张T4可分配 |
| 显卡遥测 | 共4张Tesla T4，每卡15360MiB，当前均Unallocated、利用率0；这是真实盘点时刻，不是持续保证空闲 |
| 旧Coder/PG | lab-coder-pilot内各1个Ready副本，仍有emptyDir，镜像基础层与注入Coder版本不能混同 |
| 存储 | 无StorageClass，lab范围6个PVC；NFS/项目配额仍依赖历史现场核验，当前未重新做写入/挂载验证 |
| 其他现存平台 | lab-portal内portal/Keycloak/lab-operator/lab-ssh-publisher运行，另有lab-ssh、lab-storage-system |
| 发布入口 | 现有Coder Service为ClusterIP/18443，Ingress列表为空；不能假定写Ingress即能对外访问，实际外部路由机制仍需明确 |

只保存白名单 metadata/容量/遥测到忽略的 `target/candidate-preparation/read-only-cluster.json` / `read-only-routing.json`，未输出环境变量、Secret、GPU UUID或私钥。已知现有namespaces：lab-coder-pilot、lab-coder-pilot-ws、lab-coder-telemetry、lab-portal、lab-ssh、lab-storage-system。新候选不要覆盖它们。

## 为何不能直接apply现有材料

- `services/lab-policy/deploy/README.md`仍教旧bridge注入，并把移除URL/关闭gate当回滚；与当前官方API/helper/最终准入方案冲突。
- runtime README仍指定`v2.38.7+lab.local.password`。候选需验证官方原始产物，旧定制包只保留恢复用途；不能为了“去fork”丢掉登录/账号/密码等用户功能。
- 镜像digest、数据库/服务凭据、候选公开origin/应用wildcard/实际模板UUID还有占位。生成YAML不等于可部署，文件SHA不等于OCI image digest。
- 无StorageClass时动态PVC方案不能想当然；旧PG在emptyDir，替换旧Pod可能同时丢数据库与手工注入的运行文件。
- 已有另一套门户/身份/控制服务，不能创建同名资源、重复接管账号或修改其Keycloak配置。候选应旁路、隔离测试身份与目录，正式切流另议。

## 执行路线

1. W1准备可重建官方/自有运行产物、DB/NFS保全与恢复包；W2做固定官方鉴权兼容和真实ID/配置校验；W3做隔离候选与原生连接/网络/TLS操作包；W4做中文小修、正式静态包和同源路由输入。四者可并行，提示词见 [R6](workers/ROUND6.md)。
2. 统筹先审查产物、配置接线、可重复本机验证和离线渲染。缺真实digest/输入的入口必须拒绝执行；不把“后面填”当可上线。
3. 材料具体后，用户和统筹逐项执行需要管理员的备份/候选部署/恢复/真实验收；先保留旧运行来源，再创建旁路候选，不停旧库/旧Coder，不切流。
4. 候选真实测试包括新账号/Home、CPU/GPU权限与账本/停止释放、真实终端/Jupyter WebSocket/VS Code/SSH、重启数据保留和回滚。实际NAS与长期备份/性能待相应硬件与制度具备。

这是已授权的下一阶段准备，不是对现场写操作的扩大授权。worker遇到权限依赖继续交代码/清单/复演和明确未执行项，不索取root，不借特权容器或宿主socket绕过。
