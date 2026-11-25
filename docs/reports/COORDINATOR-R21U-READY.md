# R21U：复验通过，两后端镜像已备妥

2026-11-25。已读 W2-R21U-F（df4eeb6，报告57edf18）及中央未提交 W5-R21U-F.md；W3 3eb2cb9/报告7a04661按前次结论接受。原 W5 文件保留，不代提交。

## 接受与集成

- W2 先按 workspace 取最高 spec_revision，再关联该 binding 的准确 reservation_id 排除 RELEASED/EXPIRED，不再回落旧有效代。超过 expires_at 的 RESERVED 继续保留。共享 workspaceViews 与 observation fencing 未改。
- W5 真实 cmd/lab-policy + 随机 PG 的同 workspace 两代正反例通过；报告明确真实身份为新代，binding未删除。公开历史 HTTP 因其本机未配置 Coder access 未直接验证，该边界仍保留。
- W2 a9e2d56/df4eeb6、W3 3eb2cb9及三份 worker 报告已按各自范围合入中央；应用构建来源 c5d2210。中央 Runtime 受影响六类定向回归通过，两后端实际 Linux/amd64 静态构建通过。

## 已准备且预检通过

目录 `/home/jay1an/coder/development/target/prepare-control-r21u`：两个 binary、基于现有 r10 缓存的实际 OCI 归档、准确镜像引用、仅改 image 的两份审阅 patch、导入/发布入口和 PLAN。没有新下载、门户重建或额外 SHA 清单。

只读预检、两部署真实 API server dry-run、实际 OCI 架构/非root用户核对通过；导入入口非root在写入前拒绝。保留四PVC完整 spec/UID、原CPU Pod UID/Ready及门户身份/Pod配置的预检通过。发布入口只允许 lab-policy/lab-policy 与 lab-runtime-system/lab-runtime，提交时用 resourceVersion 保护，仅替换对应 container image，不写 Secret/RBAC/Home/额度/网关/数据库记录。

当前未导入这两个镜像、未发布新修复；现场仍 R21T。所有 worker 暂停，不新增派工或重复旧矩阵。

## 已授权阶段的续接

用户在 lab-control-01 终端完成需 sudo 的节点缓存导入：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-control-r21u/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-control-r21u --execute
```

预期 imported=true、count=2、services_updated=false。之后统筹继续同一已授权服务修正阶段，无需再确认范围：

```bash
python3 /home/jay1an/coder/development/target/prepare-control-r21u/tools/publish_observers.py \
  --bundle /home/jay1an/coder/development/target/prepare-control-r21u --execute
```

随后看真实 Desired 是否只剩当前有效代、旧缓存无需手清且连续两轮观测正常，核实原CPU/四PVC/门户保持，再进入真实 Home 初始化与门户流程。当前本机通过不等于这部分现场已通过；公开历史 HTTP 现场仍待核对。若发布中止，保留数据与证据，先定位再续接，不自动删卷或清账本。

## 执行进展与用户新指令

用户随后完成2镜像导入。统筹已执行上述publish入口，返回updated=true/services=2，portal_changed=false/home_changed=false，原四PVC/CPU工作区保持。其后用户要求停止更新，准备关机做网口升级；立即停止后续部署与联调。连续两轮观测及公开历史/Home流程尚未现场验完，勿读本报告前文“准备”误以为镜像仍未导入，也勿把Ready写成全部通过。PLAN和checks/published.json为实际记录；网络配置和关机未执行。
