# R14H接入包：先恢复Runtime，Home阶段等待NFS修订

实际包 `/home/jay1an/coder/development/target/prepare-home-r14h`；[验收结果](../reports/COORDINATOR-R14J.md)。

Runtime修订已通过，镜像已离线构建；Home的多用户NFS保留/读回/失败重试仍待原W1修复，PLAN含阻断原因，当前不能执行host阶段。

目前只执行单镜像导入（用户在lab-control-01终端输入sudo密码）：

```sh
sudo python3 /home/jay1an/coder/development/target/prepare-home-r14h/tools/home_ops.py \
  --bundle /home/jay1an/coder/development/target/prepare-home-r14h --phase import --execute
```

收到 `imported: true` 后统筹续接：

```sh
python3 /home/jay1an/coder/development/target/prepare-home-r14h/tools/home_ops.py \
  --bundle /home/jay1an/coder/development/target/prepare-home-r14h --phase runtime --execute
```

后者只更新已有Runtime镜像/副本数，等真实controller报告两NamespaceReady并核验PVC=1及精确容量，不安装存储服务或伪造HomeReady。Policy/Portal及网关不改。

存储修订通过后统筹更新payload、清除已知失败阻断，再交具体主机安装步骤；不要自行删除PLAN中的阻断字段。异常保留现有数据、Namespace和配额；必要时只暂停Runtime至0，恢复入口及其他服务不需要操作。
