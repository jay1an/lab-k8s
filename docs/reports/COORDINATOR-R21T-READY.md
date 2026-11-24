# R21T：W3/W5已验收，离线镜像与服务更新包已准备

2026-11-25。已读原W3报告7f55871、源码2964291及中央未提交W5-R21S报告（保留原文件未改）。两处修订接受并cherry-pick为e5f6c72/55c2e0a。中央仅复跑新增Snapshot真实触发回归及正式RBAC渲染，均通过，不重复存储/认证/GPU矩阵。

target/prepare-home-r21t已实际准备两后端binary、production Portal、三个OCI归档、3个精确Deployment patch、2个Runtime ClusterRole及只读/显式执行工具。所有构建复用现有缓存，无新下载。Portal真实OCI/UID101的nginx -t通过。导出OCI摘要与本地存储摘要可能不同，部署引用已取导出清单的真实值，不编造digest；不引入额外SHA流程。

预检已通过：两工具只读、非root导入拒绝、三Deployment和两Role服务端dry-run。Portal现场旧portal-site整站静态挂载会覆盖新镜像，发布patch已改为仅identity-config.json单文件投影；现有公开登录/退出配置schema为lab.identity-runtime.v1，保留原ConfigMap。Runtime存储角色Secret尚不存在，计划在授权发布时从Policy既有storage key于内存中建立投影，不提前读取值或生成新token。VAP实际表达式与候选相同，旧两owner范围保留。

准确范围与操作入口：deploy/platform/longhorn/PUBLISH-SERVICES.md。计划更新三个既有服务、初始化/备份后台权限与配置，并由Policy启动应用新增表字段；不切换真实Home、不改账号/额度/网关/证书。四份现有PVC完整spec和原CPU工作区身份均纳入保护后验。

当前state=ready_waiting_service_update_approval。尚未真实导入/发布/改Secret或数据库；不是“门户Home已经接通”。待用户确认这个具体服务阶段后，终端仅需一次control导入3镜像，统筹继续同一已授权发布。W1/W2/W3/W4/W5本轮均不再返工，无新worker。后续真实Home、跨用户授权和自动备份状态由联合阶段验证。
