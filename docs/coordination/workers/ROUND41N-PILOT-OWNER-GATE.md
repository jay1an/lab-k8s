# R41N 实卡试点账号范围复核

固定基线 `6f58085` 上叠加 W2 `21b7466`、`6f419e3`，以及 W3 `5d7acc7`、`dca56ec`、`60605ae`。复跑记录位于中央 `target/review-r41n.U85AtdsD/`。

- 隔离 PostgreSQL 中两个账号均有有效候选。配置单个 owner 后，试点只读到本人候选，核验本人 200、另一账号 403，`desired-state`、`active-pods`、`observations` 均为 403。共享 Runtime 按原范围读取。
- 启动校验检查原始字符串，而空格或逗号分隔的空条目解析后没有 owner。实际回环 Policy 进程在这两种配置下均启动，到期候选接口返回 200。零 owner 情况沿用允许全部的判断。双账号隔离测试中，试点凭据看到了两个候选，且核验另一账号返回 200。见 `startup-results.log` 与 `policy-http.log`。
- W3 渲染测试通过，保留独立 Runtime 和既有的官方 Coder 回环凭据证据。现场仍未部署试点实例或签发专用凭据。两台计算节点 Ready，四张 T4 预检时均空闲。

## 直接发给 W2

沿用 `worker/w2-round6-auth-evidence`，起点 `6f419e3`。把 `pilot-expiry` 的启动条件从原始环境变量非空改为解析后恰有一个合法、非零测试 owner。缺失、纯空白、仅分隔符、非法 UUID、多个 owner 均须拒绝启用该角色。两个到期入口也要独立拒绝空范围，保留共享 `runtime` 的现有行为。把最终 Policy 配置渲染成供现场使用的部署配置，明确专用凭据 Secret 的引用、绑定的 owner 与原有 Runtime、Storage、Provisioner 凭据并存的效果，提交只含合成配置。

用实际启动路径逐项验证配置拒绝，再用双账号且各有有效候选的隔离数据库验证测试账号候选和本人核验通过，其他账号与普通 Runtime 入口返回 403，共享 Runtime 行为保持。可复用中央上述目录的 `check-startup.py` 和两个 Go 探针，反例判据改为拒绝。交独立产品提交、可渲染配置的文件路径和日志。W3 的 `60605ae` 渲染材料可复用，本轮无需重发给 W3 或 W5。
