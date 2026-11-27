# 原 W3 R26F：补生产入口、网络负例并消费已到的镜像

沿用原树/分支，安全同步中央本轮最新材料，不reset/覆盖未提交文件。
66ceab1两项真实脚本测试已在中央通过，初始化workingDir/非root边界保留；网络仍只准备不apply。

只补下列缺口：

1. **已READY旧Home的实际调用路径**：当前修订仅HomeInitPodObject，而home_task.go中
   只在`!user.Home.Initialized`才调用ensureHomeInit。已READY/Initialized旧用户启动工作区
   不会执行这段修复。请通过受控的普通工作区启动路径处理（可共享非root初始化例程），
   不靠重置真实DB/重建PVC/让管理员逐用户重跑Home任务。补“Initialized=true旧Home→正常
   工作区启动→dev可写”的调用点测试；不能只直接调用HomeInit函数证明接线。
2. 自动改名必须限于已确认root属主的空遗留目录，不能把用户自己故意设为不可写的空目录
   也改掉。现测试用当前UID的0555目录代替root，未证明这一边界。保留symlink/非空拒绝、
   正常目录/数据不变。共享盘多个容器可能同秒且PID相同，备份名不能仅日期+PID；避免mv
   进入已存在的备份目录，补唯一保留与并发不挪走已可写目录的用例。不递归chown/777/提权。
3. **网络仅缺几处定点修正**：same-owner UDP目前只有egress、没有ingress；现有K8s规则
   只允许TCP，因此无法双向收包。补same-namespace工作区UDP入站，仍不跨owner放业务。
   dev_host IPv4正则接受999.168.1.5/192.168.1.999/带前导零，ports接受True；严格解析并拒绝。

准确复现：
```bash
python3 /home/jay1an/coder/development/scripts/review/r26-regressions/network_check.py \
  --source /home/jay1an/coder/worktrees/w3-round6-joint
```

4. **W1已到，不再写“等W1”**：真实handoff在中央
   `target/review-r26/image-handoff.json`。OCI
   `/home/jay1an/coder/target-r26/cpu-dev-diag.oci.tar`，实际manifest引用：
   `lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737`，
   新环境ID `cpu-dev-diagnostics-2026.11-r26`。这是manifest，不是3b6ad56f镜像config ID或44897归档SHA。
   给受控模板/变量的新目录接线准备与真实导入步骤，旧环境ID仍指旧镜像，不改immutable含义；
   不创建/启用真实模板、不重启用户Pod。W5同时独立验镜像只读根与ping，你可先准备材料。

当前真实Pod的ping_group_range是`0 2147483647`（普通UID31011读取，证据中央
`target/review-r26/ping-group-range.json`）；不要根据Buildah独立netns的`1 0`就要求改全主机sysctl
或加NET_RAW。维持真实Pod根只读/drop ALL/不提权，网络规则与VPN仍是离线准备。

交 `docs/reports/W3-R26F.md`，只测生产调用点/目录边界与上述renderer负例，不重跑旧矩阵/
下载/SHA。不得SSH/集群/账号/Secret/个人文件/数据库写/工作区启停，不新worker。
