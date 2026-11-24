# R21M Longhorn基础试点执行范围

**2026-11-24 23:12 SGT基础安装已执行。** 两compute各14镜像准备成功；Longhorn 1.13.0及CSI实际部署，26个Pod全部Ready且仅在compute，lab-home-longhorn已创建，两盘仅/data/longhorn。control专用NFS活动导出包含两compute，Longhorn BackupTarget实际available=true。旧CPU工作区仍Running/Ready，现有Home未切换。

NAS脚本末尾曾因control连接自身LAN地址2049超时而误报，导出本身已成功。已改为检查本地NFS监听，不放宽防火墙；16项针对检查及真实监听检查通过。本次NAS不必重跑。真实备份/恢复尚未验证。

两compute的Longhorn Node仍报multipathd运行兼容性告警，先用下方只读步骤确认设备用途，再决定处理；不盲停服务、清空映射或修改系统盘。dm_crypt未加载是另一个可选加密检查，本次使用未加密V1卷。脚本源为同目录host_prepare.py，默认只读；--execute必须在用户终端sudo。同一基础范围已授权，不重复确认。

准备目录：`/home/jay1an/coder/development/target/prepare-longhorn-r21m-foundation`。14份现有归档（13 Longhorn+1 init），逻辑约3.16GB，复用本地文件不重新下载；chart及values/SC已离线渲染。inputs.json和cluster-commands.json给出准确文件/引用/待执行命令，没有真实Secret。

## 范围

1. 两compute只安装缺少的open-iscsi/nfs-common；使用任务私有USTC来源/缓存，签名校验默认，总限速低于5MB/s，逐节点串行，不改全局APT源/代理，不升级整套系统。网络失败时停止，不假成功。
2. 启用iscsid、加载iscsi_tcp；核对节点名和/data挂载UUID后，仅建/data/longhorn专用目录，导入/核实14镜像。系统盘不参与，已有不明非空目录不接管，不格式化/改分区/整盘quota。
3. control /data只建/data/lab-longhorn-backup专用目录及一个独立NFS导出片段，客户端仅两compute；exportfs重载，保其它导出/个人文件和当前服务。
4. 主机完成后统筹给两compute设置默认盘资格，安装Longhorn 1.13到新longhorn-system namespace，新增lab-home-longhorn SC。manager/driver/UI/系统管理组件及share-manager数据面限compute，control不放副本。所需CRD/RBAC/CSI来自所选官方chart。
5. 本阶段不转换现有Home，不创建测试Home/工作区，不修改账号/数据库/网关；CSI基础健康后再准备两owner的小容量功能试点。

## 历史已完成终端步骤（仅留重建参考，不需要再跑）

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

## 下一步只读兼容性检查

在control终端逐台执行，密码只在终端输入：

```bash
for lh_node in 10.0.0.213 10.0.0.110; do
  ssh -t "jay1an@${lh_node}" 'sudo multipathd -k"show maps" && lsblk -o NAME,TYPE,MOUNTPOINTS' || break
done
```

输出为空/只有表头也需结合块设备TYPE核对；如有mpath映射不能直接停服务。此命令只查询，不修改设备。Longhorn官方说明：https://longhorn.io/kb/troubleshooting-volume-with-multipath/ 。真实Home卷测试待此项明确后进入下一阶段，不因为基础安装成功就声明用户链路通过。

## 验证边界

主机前置和集群安装已实际完成，上方历史“随后”步骤均为重建参考。现场证据在准备包verification/foundation-live.json，记录26/26 Ready、两个实际磁盘和BackupTarget available=true。两compute无免密SSH，磁盘多路径实际用途仍需用户终端查询。真实RWX卷挂载、隔离、写满扩容、NAS备份恢复以及新Home连接留下一阶段；当前不创建新测试Home，不修改旧PVC/账号/数据库/网关。
