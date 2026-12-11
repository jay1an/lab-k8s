# 发给 W2 · 新普通成员开通与 Policy 凭据轮换

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`，以中央 `3b63ba93ef4a4236a518da975170ac6d6bf0a96a` 为对照。与 W1、W3、W4 并行。先读 `AGENTS.md`、`docs/reports/COORDINATOR-R43-REVIEW.md`，参考 `deploy/coder-candidate/home-pilot-r22/operator/create_members.py`、`activate_homes.py`。旧操作脚本绑定 r22 测试成员和退役域，只参考官方接口与步骤。现网 Coder OIDC 自动注册关闭。

1. **先交一名普通 CPU 成员开通的最小候选。** 复用现有 Keycloak、官方 Coder、Policy 管理和存储接口。由真实 OIDC 登录核对 Coder / Lab 同一 UUID 及普通角色，再登记 Linux 身份与 CPU/RAM 额度；GPU、Scratch、开发出网按现有默认关闭。等待 W3 的同 UUID 命名空间及准入准备通过，再请求 `lab-home-longhorn` 个人盘。容量和首个工作区规格由统筹从批准的试用配置传入。
2. 开通步骤可重复运行。验证同名冲突、部分成功、失败重试、普通用户越权、错误 UUID、重复 Home 请求和凭据脱敏。个人盘就绪以真实 Home 状态和 PVC 观测为准。把双方需要交接的 UUID、命名空间就绪判据、Home 状态和错误契约先发到报告供 W3/W4 对照。应用到现场由统筹从一个指定账号执行。
3. 后续交付 Policy 读取 Coder 凭据的到期观测、轮换与回退。沿用 `workspace:read`、`template:read`、`user:read`，用隔离环境证明新凭据读取成功、上一份撤销前可回退、普通工作区获取不到该凭据。运行输出只记录到期时间和状态。

交付 `docs/reports/W2-R44.md`、最小候选及可复现测试。账号开通候选和凭据轮换可分别交付。由统筹执行现场步骤和交付密码，worker 使用隔离身份、数据库与临时目录。
