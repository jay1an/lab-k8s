# R34：旧地址与临时 NAS 清理

2026-12-02，用户已要求清理旧10.0.0.x依赖；临时NAS有遗留数据时迁入真实NAS。用户随后允许删除旧账号，但两个旧账号中包含当前管理员，不能按“旧账号”直接批量删除。

## 账号核实

| 账号 | Coder UUID | 实际用途 |
| --- | --- | --- |
| r8-admin | 913005cc-de2e-4ecc-a987-8dd770bcaf98 | 当前管理员；正常 OIDC `/me` 实测 Lab is_admin=true，Coder 为普通 member |
| r8-member | ef9e04e7-5ecd-4248-8d0f-00eaf4a11286 | 早期测试成员；Policy 仍 active。普通会话 Coder 查询404不足以证明账号已删除 |

用户已确认：**保留 r8-admin，将个人盘迁入 Longhorn；删除 r8-member 及无用试验遗留。** 管理员 UUID/登录/角色保持；这是执行范围，不再重复索要授权。当前尚未迁移或删除。

## 现场只读结果

- 9个 Bound NFS CSI PV仍指向10.0.0.179：两份上述 Home，另7份老试验 Home/public卷。没有 Pod 挂载这些 claim。
- r8-member 的旧 Deployment 仍 replicas=1，但当前无Pod；不能把“无Pod”误写成控制器已经退役。旧 u-585608… StatefulSet replicas=0。
- 两个 Longhorn 旧试验卷指向 default；default仍是控制节点 `nfs://192.168.1.205:/data/lab-longhorn-backup`。真实用户盘与新 NAS 试验卷使用 nas-main（192.168.1.201:/nas/longhorn-backup）。
- 旧恢复PV/StorageClass含历史 fromBackup URL；这是恢复来源，不是正在连接旧NFS，不能简单替换不可变字段。
- 旧 namespace 有残留 NetworkPolicy。10.0.0.0/8 还可能表示私网排除，不能当旧主机地址统一替换。
- 控制节点受保护的 `/data/lab-longhorn-backup`、`/etc/lab-storage/executor.json`、网关实际配置需要终端sudo才能读取/迁移；未绕过。

证据：`target/review-legacy-addresses/{storage-audit,live-audit,consumers}.json`（私有文件）。

## 顺序及边界

1. 保留当前管理员入口及原 UID/GID10000、100GiB容量，迁移 Home 到 compute SSD 上的 Longhorn RWX、nas-main备份；普通用户 r22a/r22b 现有个人盘不动。
2. 用户已经允许删除的无用试验资源可按精确名单退役，先核对控制器/Pod依赖；不能凭“旧namespace”批量删。
3. 需要保留的旧目录迁至 NAS 的独立归档目录；旧 Longhorn backupstore 复制到独立NAS子目录，避免与 nas-main 已有历史直接合并。需要人机终端sudo，实际复制与恢复验证后才切换旧目标。
4. 通过正常平台/Coder/IdP接口处理账号与工作区；不直接SQL删除 subjects/homes/admins。不删除最后可用管理员。
5. 确认所有活动PV/备份/导出/旧控制器均不再依赖旧主机后，最后停用旧地址兼容 service/计算节点 route；现阶段保留。

本轮已更新仓库的候选网关/API egress默认地址、新安装Longhorn备份目标及下载偏好说明；这些是源码配置，**未 apply、未更改现网网关或默认备份目标**。旧迁移脚本/历史报告保留原始地址，不制造“全文无旧IP”的假完成。硬编码旧代理的历史 fetch-images.py 本轮未执行；后续下载不使用该旧入口。

未执行账号/卷/目录删除、NAS复制、切换备份目标或关闭兼容路由。完成这些现场步骤后再报告清理完成。

## 已查到的迁移缺口与分工

现有 `RequestHomeProvisionKind` 只在 backend_kind 为空时设新类型；已有 READY NFS Home 同容量请求会直接返回原 Home，**不是迁移接口**。不能按“再申请一次Longhorn”操作，也不能先删原PVC或临时SQL把它标成READY。

原 W2 准备最小、可审计的离线迁移状态入口；原 W3 准备复制/Retain卷交接/退役操作包，两者现在可同时开始，W3最终接线等W2的小接口与命令。原 W1 独立续GPU镜像，无存储任务依赖。W2/W3完整候选合流后，原W5只验这次迁移与白名单，再由统筹+用户执行实际迁移/主机步骤，不增加worker。
