# R14F已执行的控制服务更新（部分完成）

2026-11-18，新加坡时间。Policy与Portal已上线，真实浏览器7项通过；Runtime13基础对象已创建，但首启Lease MicroTime不兼容，已缩为0待原W3修订。两用户Namespace/Home尚未创建。详情见 [现场报告](../../../reports/COORDINATOR-R14H.md)。

Policy新镜像 `localhost/lab-policy@sha256:15e971fdee9070f7e4607167d8e940adafe8c13579f465e78ea159bca99a8645`；Portal新静态CM `lab-portal-static-r14f`。原身份、数据、目标预算、待处理任务、12PV/12PVC及网关保持。schema1—7已确认，私有写前数据库dump已验证。

实际包及私有证据 `/home/jay1an/coder/development/target/prepare-control-r14f`；当前PLAN已标记已知阻塞，不重跑其apply或重新初始化账号/库。新Runtime镜像经修订后由统筹单独续接，现有Policy/Portal不返工。

下面仅为需要时的回退说明，不是当前要求执行：

```sh
kubectl -n lab-policy patch deployment lab-policy --type=strategic \
  --patch-file /home/jay1an/coder/development/docs/coordination/executed/R14F/policy-rollback.json
kubectl -n lab-portal-candidate patch deployment lab-portal-candidate --type=strategic \
  --patch-file /home/jay1an/coder/development/docs/coordination/executed/R14F/portal-rollback.json
kubectl -n lab-runtime-system scale deployment lab-runtime --replicas=0
```

保留数据库新列/备份/Namespace和所有个人文件；不要自动整库恢复，不删除PV/PVC/目录，不停止共享NFS。
