# Coder 项目状态

W1/W2/W3 第二轮成果已直接读取并导入 `integration/review-round2`。统筹复跑 W1 的 32+55 项测试、W2 的 Go/隔离 PostgreSQL 测试、W3 的 Go 测试与两方 vet 通过；补充真实 HTTP 探针则复现官方 Cookie 登录失败、未知 Workspace/超额准入被允许、绑定重试主键冲突。模板 helper 与跨模块协议也未接通，尚不能部署。详情见 [第二轮统筹报告](reports/COORDINATOR-R2.md)，首轮记录仍保留。

技术路线仍为 [官方 Coder + 独立 Lab 服务](coordination/ADR-002-OFFICIAL-CODER.md)。已冻结 [本轮开发接口](../contracts/FREEZE-v1.1.md) 和仅供网页使用的公开 OpenAPI，准备 [第三轮任务](coordination/workers/ROUND3.md)：W1/W2/W3 定向修订，W4 可同步开发独立 Portal 的显式 fixture 预览。冻结开发目标不等于现有实现验收通过；真实网页联调要等待后端与跨服务测试通过。所有 [root 与集群写操作](coordination/PRIVILEGED-OPERATIONS.md) 继续留到用户与统筹联合验收。本轮未修改线上环境；以下为原交接的已上线状态与待办。

更新于 2026-11-13。当前一台控制节点 `lab-control-01`，两台 T4 计算节点 `lab-t4-01`、`lab-t4-02`。控制面扩展规划见 [控制面和高可用](CONTROL-PLANE-PLAN.md)。

## 已上线

- [内网入口](https://coder.lab.internal) 使用本地用户名和密码。管理员可省略邮箱创建账号，大小写不同的同名会被拒绝。建号、改密和重置接受 5 到 64 个字符。密码哈希保存在 Coder PostgreSQL。新版已实测用户名登录、5 位纯数字建号和管理员重置。
- 工作区按需填写 CPU、内存、GPU 数量和 scratch 大小，可自动调度或选指定计算节点。单个 Pod 的 CPU、内存和 GPU 在同一台节点分配。已实测两台 T4 节点调度、跨节点自动调度和个人卷挂载。
- `Cluster` 向登录用户展示各节点的 CPU、内存、GPU 调度分配和实际用量，以及逐卡型号、显存、利用率和文件系统容量。匿名请求会被拒绝，响应只提供资源状态。
- Web Terminal、Coder SSH、桌面 VS Code、浏览器 VS Code、JupyterLab 和仅所有者可访问的浏览器端口预览已验收。JupyterLab 已验证保存、内核 WebSocket 和工作区重启后读回 Notebook。浏览器预览依赖内网 DNS 与实验室 CA，Mac 代理需为 Coder 域名及应用子域配置直连例外。
- 工作区使用 `/home/<用户名>` 挂载个人卷。卷按不可变账号 ID 绑定，同一用户的多个工作区共用个人环境。Stop 和 Delete 均保留个人卷。已实测重建后文件保留。公共数据与模型卷只读。
- 同账号工作区可通过 `WORKSPACE_DNS_NAME` 在同节点或跨节点建立 TCP 直连。Calico 保持跨账号隔离。四卡分布式训练尚未验收。
- NFS 和 CSI 已在两台计算节点验证。ext4 项目配额启用后，真实写入越限返回 `EDQUOT`，并验证跨 UID 隔离、共享卷服务端只读和重建后文件保留。[存储操作手册](../deploy/storage/README.md)

## 待完成

- 建号后自动开通带硬配额的个人卷，并把卷绑定到账号 ID。当前仍需管理员在后台准备。已确认 Bob 的账号存在，`beige-hamster-30` 因缺少个人卷绑定停在预检，未创建 Pod。
- 将 Coder PostgreSQL 从 `emptyDir` 迁到持久存储并复验恢复，保留账号、工作区和模板 ID。现有 Coder 服务和节点遥测运行文件仍需在 Pod 重建时重新填充，待打包为可重建的镜像。
- 工作区 `/scratch` 当前使用计算节点的系统 SSD。大容量临时盘迁到独立数据 SSD 的方案尚待验收。
- 验证包含修复的 Kubernetes Terraform provider 版本。2.38.0 曾在创建超时后保留不完整状态，导致工作区删除需要人工处理。
- 按需要完善账号权限分级与分布式训练验收。

## 验收与回滚记录

本机 `target/coder-password/` 和 `target/coder-username/` 保存账号验收与回滚清单。`target/coder-notebooks/` 保存 JupyterLab 和应用预览验收。`target/coder-node-choice/`、`target/coder-web-ide/` 和 `target/coder-persistent-home/` 保存节点选择、浏览器 IDE 和持久个人卷验收。

[Coder 部署和工作区手册](../deploy/coder-pilot/README.md) · [集群看板构建与回滚](../deploy/coder-pilot/cluster-dashboard/README.md)
