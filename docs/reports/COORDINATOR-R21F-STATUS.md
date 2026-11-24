# R21F：计算节点离线期间的状态与开发收口

**后续更新（2026-11-24 20:19 SGT）：两compute已Ready，地址仍10.0.0.213/10.0.0.110；仅保留此前cordon的SchedulingDisabled，无其它节点taint。GPU collector、NVIDIA device plugin、CSI NFS节点组件恢复Running；workspace及metrics-server仍Pending。统筹未执行uncordon，解除后待调度对象可能立即启动。原修复提示词与依赖不变；以下20:13为恢复前历史快照。**

2026-11-24，新加坡时间；截至约20:13。只读现场检查及源码审阅，无部署、删数据、解除调度或主机修改。

## 当前现场

- control Ready，地址10.0.0.179；两compute仍NotReady/SchedulingDisabled，地址暂按旧记录，不当作当前可达地址。
- 候选PostgreSQL、Keycloak、Coder、Policy、Portal、Resources、Runtime均1/1；网关及原存储后台服务active。
- 使用现有公开候选CA验证HTTPS：`/lab/`、Coder `/api/v2/buildinfo`、Policy `/api/v2/lab/platform/meta`、IdP discovery均200。宿主机默认CA库不含候选CA，显式指定公开CA后验证成功；未关闭TLS校验。上述不等于已复验登录写入和工作区连接。
- 一个workspace替代Pod及metrics-server Pending，事件为两compute不可调度、control有未容忍taint；旧worker Pod上残留的Running不能当作节点仍在线的证据。暂不改调度位置、强删旧Pod或释放资源账本。
- 无StorageClass，无longhorn-system Namespace；Longhorn新后端未部署。control `/data`仍临时NAS，两个compute `/data`是未来卷后端，系统盘排除。

## 报告与源码审阅

已读W1 05c304b、W2 8fbc6f9/8c74eb3、W3 d3ed577/4c06faa、W4 727a173/887c406及中央W5-R21。W5通过的目标测试按其本机范围接受，不重复整矩阵。

1. W5的关键断点确认：W2 `internal/store/runtime_ops.go:15` 的HomeProjection缺backend/class/driver/requested，未Ready时W3无法从真实desired-state创建Longhorn PVC。申请和手工READY报告通过不能证明整链通过。
2. W4 `BackupSection.tsx:18/49/56`仍调用SSD sync；W2实际公开Home backup设置/POST，不具备门户所需的active/latest读取。
3. W3目前只创建PVC、解析Backup CR；Controller未接Home storage task领取/Bound与初始化结果回报，Backup观察函数也未接执行循环。此为代码待完成项，不能全部记为等真实CSI。
4. W2 storage task领取未区分backend；接入新执行器时须防止仍运行的旧NAS执行器拿到Longhorn任务。身份分配/沿用的来源亦需在首个闭环中明确。
5. W1报告声称14镜像清单，但实际`deploy/longhorn-pilot/image-list.txt`是0行；目前仅有chart缓存，镜像未就绪。下载已在原R21授权范围内，不需再等计算节点或另一次批准。

## 下一步

原W1–W4现在并行；W2先交精确接口小提交，W1先补真实镜像/CRD小handoff，W3/W4随后接线；W5在首条链路可运行时增量复验，不等镜像全下完。见[提示词及顺序](../coordination/workers/ROUND21F-OFFLINE.md)。

本轮可完成API、Controller、页面、下载缓存、离线渲染与随机库/HTTP功能测试。真实安装、跨节点RWX、用户隔离、写满扩容和NAS恢复待compute恢复后联合验证。不将卷或用户workspace迁到control来代替实测。
