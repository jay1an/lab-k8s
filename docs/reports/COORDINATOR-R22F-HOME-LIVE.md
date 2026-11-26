# R22F真实Home试点：账号与磁盘已落地，初始化器待W3修复

2026-11-26，新加坡时间。用户对完整Home/CPU/手动备份试点回复“确认”，该阶段已授权，不再为其内部修正重复问许可。

## 已实际完成

- 官方Keycloak/官方Coder API创建两个OIDC member：r22a UUID0a985f29-705f-46bb-bf6d-caf0e8915d62，r22b UUIDad3c6499-6743-4726-b209-836922715c87；实际HTTPS OIDC及Policy `/me` 同UUID、均非admin。首次登录缺姓名资料已仅为两新账号补齐，没有绕过state/nonce/TLS。测试凭据仅private/accounts.json 0600。
- 实际3webhook+2VAP的owner并集已应用，旧两owner保留、新两owner全部覆盖；Runtime owner列表也是四人。没有扩大到其它用户/全群。
- 正式lab-home-longhorn同名重建，唯一存储参数增backupTargetName=nas-main，Policy备份URL接新NAS。既有PVC/PV和旧default目标保持。
- 新账号经正常管理员API配置A2CPU/4Gi/2ws、B1CPU/2Gi/1ws及1/2Gi Home，内部storage正常接口登记UID/GID31011/31012；NamespaceReady与请求task均真实。两个Longhorn RWX PVC已Bound、实际Volume目标nas-main。
- 原部署漏POD_NAME导致WorkerID为空、不领任务，统筹已通过Downward API补齐并回填源deployment.yaml；之后实际任务已领取。无新镜像/额外角色权限、未手改账本/READY。

## 真实阻断，尚未通过

Home-init producer request10m/16Mi、limit50m/64Mi，用户Namespace LimitRange最小100m/128Mi，真实PATCH Pod被403拒绝。修正资源的标准server dry-run又暴露producer缺home-uid/gid标签，真实admission必须有两项。仅补这两项标签并使用100m/128Mi的形状已通过server dry-run，**没有实际创建替代Pod或手报init**。

另外processHomeTask每轮claim，但真实后端对未过期LEASED返回nil，未保留task会导致每个异步步骤等待5分钟。交原W3局部修同租约持续观察/过期拒收处理，不改Policy租约或抢占。

当前两Home仍PROVISIONING、PVC保留，CPU工作区及真实用户手动备份尚未开始。仅停止了统筹的等待客户端，Runtime继续正常重试；新用户不能在Home未就绪时启动。旧workspace3aaf7f16…仍有对象证据，Policy对释放409保护保留，未删除旧对象或改账本来消错；这不是本次Home失败原因。

## 下一步

原W3按R22G-W3-init-producer.md修本链→原W5按R22G-W5-init-only.md定向验；W1/W2/W4暂停，无新worker。通过后统筹只构建一个修订Runtime镜像，用户终端sudo仅导入该镜像（需要密码时再给准确命令），然后直接续接已授权阶段，不重建盘/账号，不重做NAS试验，不重新要发布许可。旧租约按正常到期/协议处理，不手改任务。

源操作器在deploy/coder-candidate/home-pilot-r22/operator/；当前授权、真实身份、请求与Home最新状态在target/prepare-home-r22f。有限非敏感故障/LimitRange/dry-run证据在target/review-r22g。初始化后还要完成最多3CPU跨节点共享/隔离/停止重建和手动NAS备份，不能提前写完成。
