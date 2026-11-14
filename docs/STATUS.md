# Coder 项目状态

W1–W4 第三轮成果已直接读取并导入 `integration/review-round3`。统筹复跑存储 37+55 项、W2 Go/真实 PostgreSQL/helper、W3 Go/vet 与基础 HTTP 集成、网页 20 项与构建，均通过。上轮官方 Cookie、未知绑定、绑定重试和超额拒绝四项回归关闭；合法 CPU 授权通过，18 份真实公开返回的完整 JSON Schema 校验通过。Portal 现可[预览界面](coordination/PORTAL-PREVIEW.md)，成功操作仍为合成数据。

新增流程验收仍失败：Home 请求未入队、Ready 回报证据不足也接受、对象观察缺身份/版本校验、未知状态仍超时退账、已获批 GPU 实例资格误判、Pending 停止不能释放、旧 UID 可退新占用、Runtime false 确认丢失重试。示例 gate start=false 已由统筹修正，主模板尚未接 gate，不能部署。详见 [第三轮统筹报告](reports/COORDINATOR-R3.md)。

技术路线仍为 [官方 Coder + 独立 Lab 服务](coordination/ADR-002-OFFICIAL-CODER.md)，公开 Portal v1.1 不变。[第四轮任务](coordination/workers/ROUND4.md) 调整职责：W1 修存储两端，W2 聚焦账本，W3 接真实模板/证据，W4 改文案并联调；[证据字段与归属](../contracts/R4-EVIDENCE.md) 已固定。所有 [root 与集群写操作](coordination/PRIVILEGED-OPERATIONS.md) 留到用户与统筹联合验收。本轮未修改线上环境；以下为原交接的已上线状态与待办。

更新于 2026-11-14（新加坡）。现网基线仍为一台控制节点 `lab-control-01`，两台 T4 计算节点 `lab-t4-01`、`lab-t4-02`。控制面扩展规划见 [控制面和高可用](CONTROL-PLANE-PLAN.md)。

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
