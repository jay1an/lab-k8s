# 实验室算力平台

基于 Kubernetes、官方 Coder Community、Longhorn 与独立 NAS 的实验室开发平台。
中文门户负责资源申请、审批、个人磁盘、备份状态和资源看板；Coder 提供工作区、终端、SSH、VS Code 与 JupyterLab 连接。

代码仓库：[jay1an/lab-k8s](https://github.com/jay1an/lab-k8s)。本仓库保存平台源码、接口契约、部署配置、测试及开发记录。

## 当前进度

截至 **2026-12-01（新加坡时间）**：

- 现网最近完成 **R29**：管理员与成员读取同一份个人磁盘用量观测，门户统一个人磁盘入口，修正历史任务状态文案。
- 已验证 CPU 工作区创建、连接、停止后的计算额度释放、个人数据保留，以及终端、SSH、VS Code Web 与选定环境的 JupyterLab。
- 新个人 Home 采用计算节点 `/data` SSD 上的 Longhorn RWX 卷；同一用户可跨工作区共享。NAS 承担备份和公共数据存储。
- 仍有旧账号使用控制节点 `/data` 的 NFS Home，尚未全部迁移。显示未知用量不能解释为磁盘为空。
- **R30G 功能验收已通过，尚未上线**：真实采集入口→观测 API→隔离数据库的五种场景与页面目标已验证，源码已合入。下一步准备持久采集后台、最小权限、60 秒周期和安装发布接线；数据库 migration 0026 尚未执行，现网仍为 R29。详见 [R30G 验收记录](docs/reports/COORDINATOR-R30G-ACCEPTED.md)。
- GPU 库存、配额和受控模板已有准备工作，不能据此推断所有 GPU 型号与完整 GPU 工作流均已通过现网验收。

具体已验证范围和限制见 [当前状态](docs/STATUS.md)、[R29 上线记录](docs/reports/COORDINATOR-R29-LIVE.md) 与 [R30 工作范围](docs/coordination/DISK-OBSERVATION-R30.md)。历史报告中的旧 IP、待执行命令和完成状态须按时间阅读，不能直接重跑。

## 新成员从哪里开始

建议按以下顺序阅读，无需先翻完全部历史报告：

1. **本页**：了解平台目标、组件分工、当前节点与存储布局。
2. **[当前状态](docs/STATUS.md)**：先看最上面的最新条目，区分“源码验收通过”“等待发布”和“已经上线”。
3. **[开发与协作](CONTRIBUTING.md)**：了解个人代码目录、Git 分支和 PR、测试入口及开发账号权限。
4. **[架构决策](docs/coordination/ADR-002-OFFICIAL-CODER.md)** 与 **[接口契约](contracts/lab-platform.v1.1.openapi.yaml)**：理解官方 Coder 和自研组件的边界，再看自己负责的源码。
5. **最新任务报告**：当前为 [R30G](docs/reports/COORDINATOR-R30G-ACCEPTED.md)，了解已验证内容、剩余工作和后续依赖；旧报告仅在排查对应历史问题时阅读。

修改门户从 `web/lab-portal` 开始；权限、申请审批与磁盘 API 从 `services/lab-policy` 开始；调度、准入和工作区控制看 `services/lab-runtime`；主机存储与观测入口看 `services/lab-storage` 和相关 `deploy` 目录。

仓库描述的是已提交代码和有日期的验收记录，**不是实时监控，也不是整套服务器备份**。当前运行状态通过集群与门户核实；密码、个人 kubeconfig、私钥、实际 Secret、数据库和镜像缓存由管理员在需要时单独提供或授权。

## 环境

| 设备 | 当前 IP | 职责 |
| --- | --- | --- |
| lab-control-01 | `192.168.1.205` | 控制平面、平台服务；保留部分旧 NFS |
| lab-t4-01 | `192.168.1.210` | 计算、GPU、`/data` SSD |
| lab-t4-02 | `192.168.1.211` | 计算、GPU、`/data` SSD |
| 独立 NAS | `192.168.1.201` | NFS 公共数据和备份，不加入 Kubernetes |

门户入口：`https://coder-candidate.lab.internal/lab/`。客户端须配置内网域名解析并信任对应 CA。
NAS NFSv4 共享为 `192.168.1.201:/nas`。旧 NFS 的 `10.0.0.179` 兼容地址与路由仍有依赖，不能直接删除。

## 目录

| 目录 | 内容 |
| --- | --- |
| `services/lab-policy` | 身份接线、Lab 权限、申请审批、预算与存储状态 API |
| `services/lab-runtime` | 工作区与 Namespace 控制、准入、存储初始化 |
| `services/lab-resources` | 资源观测服务 |
| `services/lab-storage` | 主机侧存储工具与执行器 |
| `web/lab-portal` | 中文 React 门户 |
| `contracts` | API 和跨组件语义约定 |
| `deploy`、`clusters`、`helm-values` | 部署、模板、发布与现场操作配置 |
| `images`、`coder-templates` | 工作区镜像与 Coder 模板 |
| `scripts` | 验收、排查与运维脚本 |
| `docs` | 需求、方案、开发进度与验收报告 |

开发从 [CONTRIBUTING.md](CONTRIBUTING.md) 开始；架构依据见 [ADR-002](docs/coordination/ADR-002-OFFICIAL-CODER.md)。

实际密码、令牌、kubeconfig、私钥、数据库备份与个人文件均留在服务器的受保护位置。`target/` 下的现场制品和私有证据不属于源码发布内容。
