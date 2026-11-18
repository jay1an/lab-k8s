# R14F已准备：控制服务先行

已部分执行：Policy/Portal已上线；Runtime首启格式错误已暂停，原包apply已阻断。最新状态见 [R14H现场报告](../reports/COORDINATOR-R14H.md)，下面保留原计划与回退说明，不重跑旧镜像。实际私有包：`/home/jay1an/coder/development/target/prepare-control-r14f`。

执行范围：导入Policy、Runtime两个新镜像；先备份候选Policy库，更新Policy（自动加法迁移0006/0007）；部署13个Runtime基础对象；由仅两owner的真实controller创建资源空间并报告；校验PVC=1与预算对应的容量后更新Portal静态ConfigMap。保留现有账号、预算、pending任务、所有数据、门户identity与网关。

没有存储执行器、个人目录/卷、Webhook/VAP、模板或工作区写。W1删除保护修复后再准备真实存储部署。

用户在lab-control-01终端执行（sudo只用于导入，不索要聊天密码）：

```sh
sudo python3 /home/jay1an/coder/development/target/prepare-control-r14f/tools/control_ops.py \
  --bundle /home/jay1an/coder/development/target/prepare-control-r14f --action import --execute
```

收到 `imported: true` 后，统筹检查 `evidence/imported.json`，再执行已准备的控制服务步骤：

```sh
python3 /home/jay1an/coder/development/target/prepare-control-r14f/tools/control_ops.py \
  --bundle /home/jay1an/coder/development/target/prepare-control-r14f --action apply --execute
```

默认不带 `--execute` 只检查。输出的 `home_provisioned=false` 是本阶段真实边界；NamespaceReady不能等同HomeReady。

失败时先查看私有evidence及相关Pod事件；不执行批量清理。需要回退时只恢复保存的两个patch并停止Runtime：

```sh
kubectl -n lab-policy patch deployment lab-policy --type=strategic \
  --patch-file /home/jay1an/coder/development/target/prepare-control-r14f/manifests/policy-rollback.json
kubectl -n lab-portal-candidate patch deployment lab-portal-candidate --type=strategic \
  --patch-file /home/jay1an/coder/development/target/prepare-control-r14f/manifests/portal-rollback.json
kubectl -n lab-runtime-system scale deployment lab-runtime --replicas=0
```

这些是回退说明，不是当前执行指令。保留私有dump、加法schema列、Namespace、quota与用户文件；不自动DROP数据库、不删除PV/PVC。
