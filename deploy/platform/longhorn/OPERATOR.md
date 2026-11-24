# R21M Longhorn基础试点执行范围

本机接口验收已通过。**用户已明确确认执行本基础阶段**；当前等待用户终端完成主机密码步骤，尚未安装/导入/变更集群。脚本源为同目录host_prepare.py，默认只读；--execute必须在用户终端sudo。主机完成后统筹继续已授权的Longhorn/CSI安装，无需重复确认同一范围。

准备目录：`/home/jay1an/coder/development/target/prepare-longhorn-r21m-foundation`。14份现有归档（13 Longhorn+1 init），逻辑约3.16GB，复用本地文件不重新下载；chart及values/SC已离线渲染。inputs.json和cluster-commands.json给出准确文件/引用/待执行命令，没有真实Secret。

## 范围

1. 两compute只安装缺少的open-iscsi/nfs-common；使用任务私有USTC来源/缓存，签名校验默认，总限速低于5MB/s，逐节点串行，不改全局APT源/代理，不升级整套系统。网络失败时停止，不假成功。
2. 启用iscsid、加载iscsi_tcp；核对节点名和/data挂载UUID后，仅建/data/longhorn专用目录，导入/核实14镜像。系统盘不参与，已有不明非空目录不接管，不格式化/改分区/整盘quota。
3. control /data只建/data/lab-longhorn-backup专用目录及一个独立NFS导出片段，客户端仅两compute；exportfs重载，保其它导出/个人文件和当前服务。
4. 主机完成后统筹给两compute设置默认盘资格，安装Longhorn 1.13到新longhorn-system namespace，新增lab-home-longhorn SC。manager/driver/UI/系统管理组件及share-manager数据面限compute，control不放副本。所需CRD/RBAC/CSI来自所选官方chart。
5. 本阶段不转换现有Home，不创建测试Home/工作区，不修改账号/数据库/网关；CSI基础健康后再准备两owner的小容量功能试点。

## 已授权的终端步骤（按顺序执行）

在Mac终端按顺序处理两compute；密码只在终端输入。两台串行，避免并发APT下载。

```bash
lh_bundle=/home/jay1an/coder/development/target/prepare-longhorn-r21m-foundation
for lh_node in 10.0.0.213 10.0.0.110; do
  if ssh "jay1an@${lh_node}" 'test -f /home/jay1an/prepare-longhorn-r21m-foundation/inputs.json'; then
    scp -3 "jay1an@10.0.0.179:${lh_bundle}/tools/host_prepare.py" "jay1an@${lh_node}:/home/jay1an/prepare-longhorn-r21m-foundation/tools/host_prepare.py" || break
  else
    scp -3 -r "jay1an@10.0.0.179:${lh_bundle}" "jay1an@${lh_node}:/home/jay1an/" || break
  fi
  ssh -t "jay1an@${lh_node}" 'sudo python3 /home/jay1an/prepare-longhorn-r21m-foundation/tools/host_prepare.py --bundle /home/jay1an/prepare-longhorn-r21m-foundation --role compute --execute' || break
done
```

每台最后应返回node_prepared=true、images_verified=14。已有准备包时仅更新小脚本，不再复制大归档；首次处理的节点才复制全包。导入时流式保留标准OCI成员，排除下载器残留的根manifest.json/index-manifest.json，避免containerd误判Docker格式；不修改/重新下载归档。镜像内置完整性检查保留，不另做SHA发布检查。

随后在control终端：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-longhorn-r21m-foundation/tools/host_prepare.py --bundle /home/jay1an/coder/development/target/prepare-longhorn-r21m-foundation --role nas --execute
```

最后nas_export_prepared=true；这只证明主机导出已准备，不表示真实备份/恢复成功。统筹核对结果后执行包内cluster-commands.json中的三个集群命令（命令级绕过API代理），等待组件健康并检查control无数据面/副本。任何失败停止该阶段，保留数据和日志，不自动删用户PVC或卸载其它平台。

## 验证边界

脚本护栏测试、control只读挂载/NFS预检、官方chart离线渲染已做。两compute无免密SSH，真实包/模块/镜像前置必须由用户上述终端步骤完成；当前未声称节点已准备。真实CSI/RWX、隔离、写满扩容、NAS备份恢复以及新Home连接留下一阶段。
