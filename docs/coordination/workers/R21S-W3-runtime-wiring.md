# 原W3：R21S，仅收口快照触发与实际部署权限

继续原工作树`/home/jay1an/coder/worktrees/w3-round6-joint`、原分支。你的已验业务起点为a7b2508；不要新开worker/分支/worktree，也不必合入统筹后续全部文档。你没有其它上下文，以下为准确任务。

## 现状和边界

Longhorn1.13.0已实际部署：只两compute的/data/longhorn；control /data作临时NAS。统筹已通过真实RWX跨节点、写满ENOSPC、CSI 1→2GiB在线扩容、NAS备份与独立2GiB恢复；这些不用重跑。旧用户Home仍NFS，Policy/Runtime/Portal尚未发布R21业务版本。

本轮只改services/lab-runtime和deploy/lab-runtime及自己的报告。不得代改W2/W4、sudo/SSH/真实集群写或server dry-run、读Secret/账号/个人文件、导入或下载镜像。不要重打基础镜像/全量认证或GPU矩阵/额外SHA/回退包。kubectl kustomize为纯本地渲染，可以运行。

## 1. 快照必须真正触发创建

services/lab-runtime/internal/controller/home_backup.go目前Snapshot spec只有volume/labels，没有createSnapshot。统筹将同样请求送真实API做server dry-run，字段仍缺失，不会自动补true；固定v1.13官方controller仅在CreateSnapshot为true且尚未创建时调用快照创建。新名字没有旧引擎快照可供观察，因此当前后台可能一直等Ready。

修正真实生产路径为spec.createSnapshot=true，保现有owner/task/lease/fencing与时间语义。补一条有意义的定向回归：fake遵循官方语义，缺false标志时不生成Ready；由真实reconcile构造请求并走到Ready快照/下一步备份。不能预先无条件塞一个Ready对象让缺字段仍过。不要重写整套备份模块。

依据：https://github.com/longhorn/longhorn-manager/blob/v1.13.0/controller/snapshot_controller.go 。统筹证据在中央`/home/jay1an/coder/development/target/review-r21s-wiring/snapshot-server-dry-run.json`，只读即可，不再连集群复现。

## 2. 修改真正会被部署的RBAC

deploy/lab-runtime/kustomization.yaml实际引用rbac.yaml，不引用w3r21_rbac.yaml。当前实际渲染：Runtime缺pods create/patch/delete、缺longhorn.io volumes get；live Runtime SA的create pods/get volumes也是no。ApplyObject是server-side PATCH，所以只补create/delete仍不够。辅助w3r21_rbac.yaml也不能代替正式入口。

- 在正式rbac.yaml落实Runtime Home init所需pods create/patch/delete，保已有读权限；给Runtime Longhorn volumes get/list/watch只读权限。不要给它卷创建/改写/删除能力来替代CSI。
- Snapshot/Backup/RecurringJob管理只给后台Runtime。正式rbac.yaml目前错误地也给lab-runtime-provisioner这些CRUD；移除provisioner的Longhorn规则，普通模板执行器不管理备份或卷。
- 统一或删除不在kustomize入口内的重复w3r21_rbac.yaml，避免继续两份规则互相误导。保其它既有工作区/准入/NetworkPolicy权限和作用域，不用此次任务重构整套RBAC或扩大owner名单。
- 对真正的kubectl kustomize deploy/lab-runtime产物检查：Runtime所需权限存在、volumes无写、provisioner无Longhorn CRUD及无新增namespace/quota管理权限。不能只检查那个未引用的文件。

中央只读结果：`/home/jay1an/coder/development/target/review-r21s-wiring/render-check.json`。部署应用由统筹后续窗口执行，worker不追求把live can-i改为yes。

## 交付

只运行受影响的controller定向Go测试及上述本地渲染检查，记录准确命令/结果和小提交到docs/reports/W3-R21S.md。不要将这些写成真实门户Home/备份接线已通过。报告最后列统筹仍需补的配置引用：storage-role token、storage-policy-url/token-file、LAB_HOME_INIT_IMAGE、LONGHORN_NAMESPACE、Policy LAB_HOME_BACKUP_TARGET；只列名字/已有引用，不读写值或生成生产凭据。

完成后由用户转给原W5定向验收；W1/W2/W4本轮暂停，统筹验收合入后再构建/准备发布三服务候选。
