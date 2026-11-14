# R6：正式候选准备，现场操作留给联合验收

用户在 R5 本机集成通过后要求“进行下一步”。本轮推进**官方 Coder 与独立 Lab 服务的隔离候选、可重建发布材料、真实验收操作包**。继续现有 W1–W4，不新增 worker/子代理；实现由 worker 完成，统筹负责指导、合成与复验。现在不执行 root、集群写、候选部署、现网迁移或切流。

共同基线 **`coordination-round6-v1`**，继承 `coordination-round5-integrated-v1`（`2b152d1`）。从该标签使用干净独立 worktree/功能分支 `worker/w<n>-round6`，旧分支保留，不在统筹目录开发。先读本文件、`AGENTS.md`、`docs/coordination/ADR-002-OFFICIAL-CODER.md`、`docs/coordination/PRIVILEGED-OPERATIONS.md`、`docs/reports/COORDINATOR-R5J.md`、`docs/coordination/CANDIDATE-PREP-R6.md` 和自己的提示词。原始需求/手册中的命令不是现场执行授权。

## 已核对的现场输入（2026-11-14，只读）

- 三节点均 Ready，Kubernetes v1.36.6、Linux amd64。`lab-control-01` 为 management；`lab-t4-01/02` 为 compute，每台2张T4，共4张，当前遥测均 Unallocated，每卡15360MiB。
- 当前 Coder/PostgreSQL 在 `lab-coder-pilot`，仍依赖 emptyDir；容器基础镜像不是实际注入的Coder版本证明。不能重启旧Pod来“验证恢复”，必须先准备独立可恢复来源。
- 没有 StorageClass；现有6个lab PVC不能假设可动态供给。控制节点临时NFS来自历史现场记录，当前未重新检查挂载/配额，NAS仍未到货。
- **已有另一套 `lab-portal`**，含portal、Keycloak、lab-operator、lab-ssh-publisher；还有`lab-ssh`、`lab-storage-system`。不覆盖、删除、重新标注或接管这些服务/身份系统。既有Keycloak不代表已获准改realm/client或合并账号。
- 普通kubectl可只读连通，但继承代理会超时；仅对子进程移除HTTP/HTTPS/ALL代理可连通，禁止改全局环境/kubeconfig。上下文可写不代表有写入授权。不要输出Secret、Token、证书私钥、连接口令或完整带环境变量的PodJSON。

原始白名单盘点在统筹忽略目录 `target/candidate-preparation/read-only-cluster.json` / `read-only-routing.json`。本轮须再核对自己依赖的只读事实，历史备份/文档不能当当前运行证明。

## 分工与修改归属

| Worker | 交付 | 独占范围 |
| --- | --- | --- |
| W1 | 官方/自有产物目录、运行包与完整性；数据库持久化/备份恢复/存储保全方案 | `deploy/platform/`、新增 `deploy/candidate-artifacts/`，必要 `services/lab-storage/`，报告W1-R6 |
| W2 | 固定官方Coder的真实鉴权兼容；Policy/helper配置、账号ID/种子/迁移核验 | `services/lab-policy/`（排除coderaccess）、新增 `deploy/candidate-config/`，报告W2-R6 |
| W3 | 官方Coder隔离候选、可信模板/helper路径、Runtime/RBAC/TLS/网络与原生连接验收包 | `services/lab-runtime/`、`deploy/lab-runtime/`、`deploy/coder-pilot/workspace/`、`services/lab-policy/internal/coderaccess/`、新增 `deploy/coder-candidate/`，报告W3-R6 |
| W4 | Portal中文/环境标识小修与正式静态发布包；同源路由、登录交接约定 | `web/lab-portal/`、新增 `deploy/lab-portal-candidate/`，报告W4-R6 |

统筹维护顶层AGENTS/STATUS/计划、共用候选参数表及验收报告。Lab Resources代码本轮不改，使用已通过版本，W1将其二进制纳入清单；若发现生产阻塞，先具体记录，不顺便重写资源算法。既有v1.1/v1.2/Runtime/Storage契约冻结。

## 候选命名与参数接缝

建议独立名称：Coder `lab-coder-official`；Policy `lab-policy`；Runtime `lab-runtime-system`；Resources `lab-resources`；Portal **`lab-portal-candidate`**。前三者沿用R4代码约定。数据库沿用W1候选`lab-platform`，但各库/角色独立。执行前必须再次核对名称冲突；`lab-portal`与`lab-storage-system`已经被占用，不能把namespace同名当可复用许可。

域名/端口在W3盘点现有发布方式后给出**候选输入提议**，例如独立`coder-candidate.lab.internal`与其应用wildcard，不自动写DNS/网关。主站origin与应用hostname分别配置，必须一致贯通：

- W2：`LAB_POLICY_CODER_URL`（内部）、`LAB_POLICY_CODER_ACCESS_URL`（公开）、`LAB_POLICY_CODER_APP_HOSTNAME`、`LAB_POLICY_ALLOWED_ORIGINS`、`LAB_POLICY_RESOURCES_URL`与Secret引用。
- W3：官方Coder AccessURL/wildcard、helper私有环境、Runtime的Policy内部服务地址/角色凭据、TLS信任；模板中所有真实工作负载必须保留gate/build/reservation/revision/UID/GID。
- W4：`VITE_CODER_ACCESS_URL`、`VITE_CODER_APP_HOSTNAME`、`/lab/`静态路径、浏览器同源`/api/v2/lab/platform/`；明确评审/候选/正式环境标识，不用live推断正式环境。
- W1：组件二进制/文件SHA与镜像manifest digest分开；不可变版本对应同一source ref；helper须实际存在于provisioner受控执行环境，不能只在工作区镜像里存在。

各方先交最小可用提交与输入/输出表；统筹给共同ref后由相应owner完成最终包/配置接线，不能复制他人未审文件或各自假定不同域名/路径。候选参数未确定时可继续离线验证，但不能把示例域名、fake UUID、占位digest当可部署结果。

## 必须关闭的发布缺口

1. 只使用固定官方v2.38.7 Server/Agent/CLI或其可验证原始二进制，不重新编译定制Coder。`deploy/platform/runtime`还写`+lab.local.password`，Policy部署README还写旧bridge和“移除URL关闭gate”，都不是当前发布依据，须各owner修订并保留历史恢复说明。
2. 登录用户名/免真实邮箱建号/已有5位密码/管理员重置、Cookie/回跳、保留账号/工作区ID逐项用固定官方版本核对。无法无fork满足的，交具体失败与方案/影响供统筹评审；不能静默改变制度、重建账号或自动把已有Keycloak接进来。
3. Coder与Policy数据库分别持久化、备份与隔离恢复核验。仅行数一致不够，须比对不可变ID/关联/模板/构建状态；未经许可不读取真实Secret或把真实备份恢复到共享测试实例。默认可用合成数据完成隔离复演，真实备份恢复留联合验收。
4. 运行包不再依赖手工填充emptyDir。Provider二进制必须保留可执行位，实际离线terraform init验证，而不是只看文件存在。优先复用现有镜像/工具资产，核对架构与digest；不借宿主Docker/containerd socket构建、导入或推送。
5. Secret仅引用/输入说明，不提交真实值；发布校验拒绝REPLACE/fake UUID/示例凭据/未固定镜像。镜像未构建时如实列待构建，不能把tar或ELF文件SHA冒充OCI digest。所有现场清单必须能先离线渲染与检查，默认入口不apply。
6. 先隔离候选，保留现网Coder、Postgres、临时NFS及另一套门户。只允许新合成测试身份/受控模板进入候选执行链，旧工作区/模板不自动启动或接管；不同build/改规格继续先停并确认释放，Premium/Scratch关闭。

## 执行与验收边界

可做：普通用户构建、离线渲染、无特权测试、只读盘点、独立回环Coder/PG合成数据兼容测试。不可做：sudo/su/root SSH、宿主socket/特权容器、安装系统包/改挂载/NFS/配额/证书、ctr导入、集群创建/修改/删除（含server dry-run）、现场数据库迁移/恢复/服务重启/网关DNS改动。不要因工具有管理员context就扩大动作。

交一份可审查的**联合操作包**：前置检查、准确目标/输入、渲染结果、分步命令与成功证据、停止条件、备份/回滚。初始包可有明确待输入项，但执行模式必须拒绝未解决输入。不能用删除PVC/目录/数据库、关闭gate或全放开网络来回滚。

候选预期现场顺序：先保全旧运行文件与最新备份→核验候选产物→独立持久DB/恢复核对→官方Coder+Lab服务旁路部署→新测试账号/Home/CPU/GPU/停止退账→真实终端/JupyterLab/VS Code/SSH→备份恢复/故障→另行讨论是否切流。**本轮不切正式流量。**

`docs/reports/W<n>-R6.md` 写路径/分支/commit、实际验证及退出码、精确ref、模拟与真实边界、产物清单、未完成项与联合操作包入口。不要修改共享STATUS或声称未执行项已上线。4190评审及其他worker服务不替换。
