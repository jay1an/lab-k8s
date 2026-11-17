# A0首次集群窗口：执行与验收完成

日期：2026-11-17（新加坡）。用户明确回复 **“执行基础阶段”**，已批准
`docs/coordination/JOINT-A0-R11F.md` 的完整A0白名单：新候选目录、11个资源、三库/角色
初始化与新实例备份。此范围无需再确认；不扩展到入口/Home/工作区/GPU或其它应用部署。

**A0已完成，实际结果通过。** 用户在管理员终端完成目录准备后，统筹完成所有已批准的
集群创建、初始化、备份与保留核验。定位 `coordination-a0-foundation-accepted-v1`。

## 现场结果

| 项目 | 实际证据 |
| --- | --- |
| 显式创建资源 | 11个，全部按create执行；2NS、3PV、3PVC、1Secret、1Service、1StatefulSet |
| 新持久卷 | 3PV与3PVC全部Bound，PV均Retain |
| PostgreSQL | `lab-candidate-r8/postgres-0`，lab-control-01，Running/Ready，restartCount=0 |
| 版本/镜像 | 真实PG18.6，使用锁定的e3d24f69…官方镜像；未更换版本或恢复旧库 |
| 三库 | coder_candidate_r8 / policy_candidate_r8 / keycloak_candidate_r8，各有独立owner |
| 应用角色 | 均NOSUPERUSER/NOCREATEDB/NOCREATEROLE，与新维护bootstrap账号分开 |
| 数据与备份 | 实际mountinfo均落在预期/dev/sda1 ext4的新候选子目录，不是容器临时层 |
| 运行包 | 新只读副本SHA与源包一致，所需可执行位保留；对应PVC已Bound，尚无Coder消费者 |
| 旧数据 | 9旧PV与9旧PVC的UID/spec/Bound状态逐项完全不变 |
| 旧平台 | 11个旧控制器仍replicas=0；3节点Ready |

数据库与备份叶子目录由用户root准备为UID/GID999，运行包副本root所有、只读模式0555，
数据根为本次新建 `/data/lab-candidate-r8`。没有对旧目录chown/chmod或改NFS/配额。

初始化前真实查询确认三库/三角色尚不存在，才执行锁定私有SQL；保存了started/completed
记录，失败不会自动重放。实际owner分别为coder_candidate_role、policy_candidate_role、
keycloak_candidate_role。未读取旧账号或旧库。

## 初始备份

已写入持久备份PVC的容器目录：
`/var/backups/lab-candidate/a0-initial-20261117T052726Z`。
对应host目录为 `/data/lab-candidate-r8/postgres-backups/a0-initial-20261117T052726Z`。

包括globals.sql、三份custom数据库dump、三份pg_restore目录和SHA256SUMS，共8文件；
全部UID/GID999、0600。三份dump均成功pg_restore --list，全文件SHA校验通过。
未向终端/对话回显SQL、密码、角色密码hash或备份内容。此项是同节点初始化备份与目录
验证，不冒充异机恢复、后续业务数据备份或NAS验收。

## 证据与配置回填

原固定执行包 `foundation-a0-v2/evidence/`：authorization.json、root-prepared.json、
verified-root-preparation.json、create-operations.json、created-objects.json、pvc-bound.json、
postgres-ready.json、live-databases.json、backup-record.json、persistent-mounts.json、
preserved-old-volumes.json、after-cluster.json、A0-RESULT.json。全部私有0600。

实际非Secret清单与root准备代码已[回填版本化记录](../coordination/executed/A0/README.md)，
无凭据或备份入Git。后续部署必须保留本次新PV名、PVC绑定、host路径及备份挂载，不能
拿旧R8默认清单覆盖；已有对象与新三库输入应复用，不重新创建/重置。

## 剩余范围

本阶段只启动候选PG，没有部署Coder、Keycloak、Policy、Portal或Runtime，没有改正式
入口、创建用户Home/工作区或分配GPU。数据库持久卷已使用，但Pod重建/异机恢复以及
真实身份/网页/CPU/GPU/PTY/IDE尚待后续联合阶段。四worker继续暂停，无需新开。

以下保留本窗口的初始只读检查与sudo交接历史。

## 已执行的只读前置检查

固定包 `/home/jay1an/coder/target-r11/foundation-a0-v2` 的默认root_prepare检查exit0：
主机/集群UID/数据盘UUID正确，新目录/Namespace/PV均不存在，源包与锁定输入SHA通过。
本次已将用户授权保存到包内 `evidence/authorization.json`，没有修改锁定的输入文件。

`evidence/before-cluster.json` 保存首次写入前实际状态，0600；摘要为3节点Ready、旧平台
11控制器replicas=0、9PV与9PVC Bound。未读取旧数据库或真实Secret。

`sudo -n true` 仍返回 `sudo: a password is required`。这不是缺少授权，也不是自动审批
拒绝；服务器需要交互认证。已请求用户在 lab-control-01 终端执行：

```sh
sudo python3 /home/jay1an/coder/target-r11/foundation-a0-v2/tools/root_prepare.py --prepare
```

密码只在终端输入，不在对话接收、不改sudoers、不借用高权限socket绕过。此入口只在
全部预检通过后创建本次新目录/复制并校验运行包，不执行Kubernetes写。

## 初始交接状态（已解除）

在最初交接时，`evidence/root-prepared.json`尚不存在，候选根尚未创建；当时没有创建
候选对象或执行SQL。随后用户回复“已执行成功”，root记录与新目录/运行包已独立核验。

之后按已获授权的固定顺序完成create、真实就绪、stdin SQL、owner与新备份PVC验证；
当前以本记录上方的完成状态为准，不重复执行这些初始步骤。
