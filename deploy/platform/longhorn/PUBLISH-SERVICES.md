# R21T：三个服务发布准备（尚未执行）

准备目录：`/home/jay1an/coder/development/target/prepare-home-r21t`。已合入W3 2964291（中央e5f6c72）及报告，W5-R21S两项通过；中央实际Snapshot回归和正式RBAC渲染检查通过。镜像业务构建来源55c2e0a，后续仅运维材料变更不要求重复构建。

## 本次待确认范围

1. 导入三份离线镜像，仅control节点的Kubernetes镜像缓存。两后端UID65532，门户UID101，全部linux/amd64；来自已有缓存，没有新下载。镜像引用取实际导出OCI manifest，保正常镜像内置完整性检查，不做额外SHA清单。
2. 更新lab-policy/lab-policy、lab-runtime-system/lab-runtime、lab-portal-candidate/lab-portal-candidate，依次等待Ready。会短暂重启这些服务。Policy启动会应用尚未执行的新增表/字段迁移，使用原Policy库，不改Coder库或重新初始化账号。
3. Runtime获得已验收Home/备份后台所需RBAC；模板provisioner不增加Longhorn权限。只发布两个ClusterRole，保现有Webhook/TLS和VAP选择范围，不全量apply带占位配置的kustomize。
4. 将Policy现有storage角色的单个key复制到Runtime专用Secret投影，只在授权执行时于进程内处理，不落盘/打印值、不更改原token。原runtime角色、TLS及其它凭据保留。接上storage-policy-url/token-file、初始化镜像、Longhorn namespace；Policy配置临时NAS备份目标。
5. 门户改为直接使用新镜像HTML；去掉覆盖整站的旧静态ConfigMap挂载，仅以subPath保留现有identity-config.json。登录/退出配置不换，旧ConfigMap不删除。

本次不创建/迁移任何真实Home，不改已有用户额度/账号、旧NFS导出、个人文件、模板、GPU、DNS/证书/网关或4GiB试验卷。已有两用户Home和两个试验PVC共4份，UID/完整spec已记录保护；原运行中的CPU工作区也记录后验。真实Home初始化/申请/跨用户授权及备份状态联调留下一步，不能因本次发布Ready就宣布全部通过。

## 已做检查

- 两后端实际离线构建、门户production构建/类型/契约及禁fixture检查通过。
- 三个镜像已实际构建、导出；OCI元数据确认linux/amd64和正确非root用户。
- 门户在真实OCI隔离、UID101运行nginx -t通过；未将chroot测试器的stdio权限问题改成产品配置。
- 三服务精确patch及两个ClusterRole通过真实API server dry-run；现有VAP表达式与候选一致，无需扩大作用范围。
- 两个操作入口只读预检通过；导入入口非root执行在任何缓存写入前拒绝。
- 尚未真实导入/发布/读写Secret值/升级数据库。

## 授权后的顺序（当前不要执行）

用户确认本次服务更新范围后，在lab-control-01终端完成需要密码的一步：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-home-r21t/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-home-r21t --execute
```

应输出imported=true、count=3、services_updated=false。这个脚本只写镜像缓存，不更新应用、目录或网关。随后统筹执行已经确认的服务更新，无需再问同范围：

```bash
python3 /home/jay1an/coder/development/target/prepare-home-r21t/tools/publish_services.py \
  --bundle /home/jay1an/coder/development/target/prepare-home-r21t --execute
```

未加--execute均只读。发布脚本拒绝服务UID、既有配置/镜像或保留PVC发生意外变化；凭据目标已存在且不一致时不覆盖。失败则停止并保数据，不自动改网关、删卷或重建账号；可在检查状态后续接，不要求另做旧数据回退包。

后验：Runtime create/patch/delete init Pod及读Longhorn卷的权限生效，provisioner不能写Longhorn备份；门户实际返回新HTML且仍提供现有登录退出配置；四份PVC身份/spec及原运行工作区保持。再由统筹与用户验公开页面及Home流程。
