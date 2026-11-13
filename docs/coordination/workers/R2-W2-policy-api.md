# 发给 W2：第二轮独立 Lab API 与权限接入

你负责 Lab API 的身份、权限、审批与账本。统筹已读取第一轮报告并复跑 Go/PostgreSQL 测试。用户新增蓝图，路线改为官方 Coder 成品 + 公开 API/受控模板 + 独立 Lab 服务与 Portal；你必须停止把新功能注入 Coder 源码，保留并完善独立后端，不重新开始、不拆代理。

## 基线与资料

仓库 `/home/jay1an/coder/development`，ref `coordination-round2-v1`，包含全部第一轮交付与统筹问题单，是修订起点而非已验收版本。可在原独立 worktree 确认干净后从该 ref 建 `worker/w2-round2`；不得重置未提交改动、改统筹目录或再 cherry-pick 第一轮成果。

必读 `AGENTS.md`、`docs/coordination/ADR-002-OFFICIAL-CODER.md`、`CONTRACT.md`、`PRIVILEGED-OPERATIONS.md`、`docs/reports/COORDINATOR-R1.md`、新蓝图与两份 tex。现网一控制节点、两台各两张 T4 的 Worker，NAS 由控制节点临时代替；不假设已有 Premium、HA 或正式 NAS。

修改范围：`services/lab-policy/`、`contracts/`、新增 `coder-templates/helpers/lab-policy/`、`docs/reports/W2-R2.md`。旧 `policy-bridge/` 可补停用说明，不能继续修补源码并作为新发布依赖。中央接线和 W3 主模板由统筹/W3 负责。

## 先交可信链路与 v1.1 候选

1. 用固定 v2.38.7 的公开 API、官方二进制/SDK 和管理员受控模板证明：真实 Coder 会话 → UUID → owner/Workspace/build/spec → Grant/Reservation → K8s 只读准入。不能依赖 wsbuilder hook 或自报 owner 标签。可先用可信模板 helper 完成同步预检/预留，或公开 API 的受控 Broker，必须说明原生 UI/API/CLI、Start/Update 的覆盖、竞态与失败关闭。
2. Lab API 直接验证官方 Coder 会话/凭据，不再让自定义 coderd 代理替你签名。普通网页不取得内部服务能力；Platform Admin 从 Lab 可信授权取，不自动把所有 Coder owner 当管理员。首个管理员使用明确受保护配置引导，不按第一请求自动授予。
3. 分开公共与内部路由、监听/网关暴露范围和服务权限。旧桥接下，统筹已复现普通用户的 bridge envelope 读取他人 `/internal/v1/snapshot` 返回 200。新增实际入口回归，禁止用普通会话调用内部 binding/usage/commit/release/snapshot；服务角色要有端点和对象范围约束。
4. 统一命名：Namespace `coder-u-<完整规范 UUID>`，owner 标签 `lab.example/owner-id=<完整 UUID>`，Home claim `home-<uuid32>`。取消 8hex 派生和 namespace 唯一索引；同用户多 Workspace 合法，owner 不可变，但新 build 的合法规格可以版本化更新。
5. 在 `contracts/` 提交 v1.1 候选：保留可兼容的公共业务接口，补 W3 实际需要的批量 desired-state、Namespace 状态、无副作用 admission/decide、资源观察/对账，以及 W1 存储任务领取/幂等状态回报。明确路径、schema、单位、鉴权、版本、缺省值与共享完整样例，不能分别宣布各自草案已冻结。

先将这部分作为可单独提交的成果交统筹审查，再补全实现。W4 依据统筹冻结的公共接口开发，不要求先上线网页。

## 后续实现与修复

- 提供真实身份适配与账号同步。`/me` 返回可靠用户名、独立管理员能力、额度/用量和 Home 状态。列清现有用户名登录、免真实邮箱、密码规则在官方 Coder 下的兼容方案；不自建第二套明文密码库、不静默丢功能。
- Home Provision 不能只写 PROVISIONING。接通 W1 任务链，持久任务 ID、幂等重试、namespace 已准备但 home 未完成的状态、可信结果校验和可恢复队列。W2 不分配另一套 POSIX/project 身份，也不替执行器运行 root 命令。
- 移除 namespace 唯一限制并提供可重复迁移；合法 Update 更新 workspace 的规格版本，而非永久冲突。绑定必须核验真实 owner、预留、build 与规格，不能随便注册一个有效 UUID。
- 预留/占用/释放按真实工作负载状态对账。现有 ReportUsage 仅存观察不够；补创建失败、Pod 长时间 Pending、进程崩溃、停止未完成、节点失联、资源真正释放的状态与补偿，不在提交 Stop 或创建 build 记录时就承诺 GPU 空闲。
- 有效额度包含仍有效 Grant；到期减少增量但不主动误删运行任务。全局账本、K8s Quota 与每池判定同口径。Admission 只读，重复 Deployment/ReplicaSet/Pod 检查不重复扣额度。
- 使用经过验证的稳定 build intent；同一次重试幂等，不同次启动/更新不能共用“workspace+transition”永久 ID。查询参数、分页、筛选及规范化签名不能在接入层丢失。
- 服务凭据按角色限制；回放保护和幂等在多副本下有效。内部敏感参数/凭据不进浏览器、用户 Terraform 状态或日志。

## 验证与交付

复跑完整 PostgreSQL 测试，新增：普通网页/会话访问内部 API 被拒、同用户两 Workspace、合法规格 Update、真实 HTTP W3 请求/响应、W1 任务回报、故障对账、不同 build 重试、无源码补丁的认证接入。

官方 coderd 可以使用已有 Linux 产物，在用户态隔离数据库/回环端口验证，无须完整 Node 构建或修改上游源码。无法完成真实证明时提供具体卡点与最小实验，不把源码猜测当通过；不得以关闭准入或给学生 K8s 凭据兜底。

root、宿主机和集群写操作仍全部留到用户与统筹联合验收。交付 `W2-R2.md`、分支/commit、v1.1 契约候选、实际与未执行测试，逐项回应 B01/B02/B03/B05。旧 bridge 标停用，不准发布。
