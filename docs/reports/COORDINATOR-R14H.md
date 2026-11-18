# R14现场推进：Policy/Portal已上线，Runtime首启阻塞已复现

2026-11-18，新加坡时间。用户回复镜像导入 `true` 后，已核对两个实际镜像别名并继续此前准备的真实控制服务部署。**Policy与R14 Portal已上线；两用户Namespace尚未创建，Home尚未READY。** 本轮没有安装存储执行器或操作个人文件。

## 已实际完成

- 写前记录12PV/12PVC；将候选Policy库导出为私有43,811字节custom dump，使用数据库Pod内匹配的pg_restore核验catalog。宿主解包工具缺libpq，已改操作器在Pod内核验，未丢弃或重做数据库。
- Policy升级到 `localhost/lab-policy@sha256:15e971fdee9070f7e4607167d8e940adafe8c13579f465e78ea159bca99a8645`，Pod1/1；真实只读SQL确认schema版本1—7。
- 两用户24CPU/64GiB/3工作区/100GiB预算未变；旧未确认的actual上限已清空，管理员原pending任务 `6dbd3680-6331-4ffb-acd8-423f10ebd1ea` 保留。
- R14 Portal ConfigMap `lab-portal-static-r14f` 上线，生产JS `index-CxQ5SXCI.js`；保留原Nginx/identity投影/网关/证书/账号。静态文件较大，改server-side apply避开last-applied注解256KiB限制，未放大ConfigMap/服务权限。
- 真实HTTPS浏览器7项通过：生产资源、原管理员身份、目标及任务保留、实际未确认语义、中文设定/实际分列、真实轮询、无JS错误。独立浏览器context，无请求模拟、TLS绕过或用户数据提交。
- 写后核对12PV/12PVC的UID/spec/Bound状态全部与写前相同。Coder、Keycloak、Policy、Portal、Resources仍各1/1，旧退役服务未恢复。

私有证据 `target/prepare-control-r14f/evidence/{backup-verified,database-after,browser-check,post-deploy-health,partial-deployment}.json`，截图 `home-target-actual.png`。dump及私有Secret不入Git。可回退的公开小patch见 `docs/coordination/executed/R14F/`。

## Runtime真实首启失败：MicroTime

已apply13个Runtime基础对象，镜像 `localhost/lab-runtime@sha256:049db9140a2dd86fd504f47e96d4a6e9a56a9c89ff2883e8c9adc93ce2c03b1b` 固定control-01。Pod曾1/1，但没有Lease或用户Namespace，不能据readiness宣称控制器已工作。

真实server dry-run精确对照：

```text
Lease acquireTime/renewTime = 2026-11-18T04:00:30.379075318Z
→ 400 BadRequest，metav1.MicroTime只能按2006-01-02T15:04:05.000000Z07:00解码
同对象改为2026-11-18T04:00:30.379075Z → server dry-run成功
```

`leaseObject`使用RFC3339Nano，`Acquire`又吞掉Create的所有错误。原mock直接存JSON未验证MicroTime，遗漏了真实API约束。新增 `internal/leader/coordinator_microtime_test.go` 对真实create/update对象的两时间字段复现失败。

已把新Runtime缩为0，保留对象/镜像/证据；没有手写Lease、Namespace或SQL伪造ready。原包PLAN标记阻断，操作器拒绝重跑已知失败部署。仅原W3按 [R14H真实Lease修订](../coordination/workers/R14H-W3-live-lease.md)补格式与错误可见性；统筹之后只重建/导入必要Runtime镜像，续跑真实NamespaceReady，不重做已上线Policy/Portal。

## W1 R14G已合入，尚有真实UID恢复缺口

W1 c21339b →中央0dd3951；原51项通过，Retain/volumeName/CSI完整绑定保护已成立，旧提示词关闭。

补测Kubernetes的真实绑定形状：PVC.metadata.uid与PV.claimRef.uid初始相等；删除PVC后、删除PV前中断，重试时剩余Retain PV仍带旧UID，而PVC已不存在。新保护把这种合法缺失当UID不匹配，无法恢复。中央在原回归文件追加一个测试，7项中原6项通过、新1项抛Conflict。

仅原W1按 [R14H带UID中断恢复](../coordination/workers/R14H-W1-bound-uid-resume.md)在删除前保存可信绑定实例证据并据此恢复；不删除或放宽已过保护。真实存储执行仍等待这个修订。W2/W4关闭，不新开worker，不全包SHA/旧认证矩阵。

## 当前边界和下一步

用户可在原HTTPS入口刷新查看新容量显示。Home仍处理中；原因仍是Runtime实际运行与存储执行链未完成，不能反复点击配置解决。

W3修后恢复真实controller→两NamespaceReady与精确容量quota；W1修后接入控制节点/data临时NAS的执行器→实际目录/硬配额/NFS/Retain卷→任务回报→HomeReady。之后才限定准入、复用CPU模板/镜像和工作区创建/停止/删除保Home的联合实验。当前无工作区/GPU/模板写，无网关或NFS配置变化。
