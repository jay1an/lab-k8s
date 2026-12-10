# 单工作区 HTTPS 出站现场试点

2026-12-10 新加坡时间。按用户授权，在 `lab-t4-01` 运行的 `r22a/blush-mollusk-13` 上分两个短窗口应用 `lab-egress-pilot-bed3deb4`。策略选择该账号、该工作区的受管 Pod，仅新增公网 IPv4 TCP 443 出站。探针为 `80b35a0`。

## 直连对照

| 检查 | 放行前 | 放行期间 |
| --- | --- | --- |
| DNS | 成功 | 成功 |
| `curl` HTTPS 下载 | 超时 | 成功，577 B |
| GitHub 浅克隆 | 超时 | 成功 |
| pip PyPI 下载 `six` | 超时 | 成功，11053 B |
| 探针退出 | 1 | 0 |

本次探针是直连模式，工作区没有注入代理环境。两个临时策略窗口均已撤除。原有 NetworkPolicy 的 UID 和规格在试点前后相同。试点时工作区仍可连现有 Coder 网关，Kubernetes API 与 NAS NFS 的私网地址未连通。现场只有一个工作区 Pod 在运行，因此其他工作区的结论来自精确选择器和原有策略对照，尚无第二工作区实测。

## Agent 检查

在临时 Home 中保留该测试 Pod 原有的可信 workspace ID，Codex 0.170.0、Claude Code 2.1.327、`dsh` 0.2.2-rc.1 均能返回版本。通用探针为隔离用户环境清理了该 ID，单独的版本检查覆盖了这一点。

- 强制 IPv4 直连 `api.openai.com` 和 `chatgpt.com` 连接超时。
- Anthropic API 通过 TCP 和 TLS，匿名请求返回 403。
- DeepSeek API 通过 TCP 和 TLS，匿名请求返回 401。
- 工作区进程未提供三种 Agent 的测试 API Key，实际登录与模型任务仍待获授权的账号验收。

证据在 `target/live-workspace-egress/20261210T101722Z/`。试点未改宿主网关、模板、账号、个人盘或全局网络策略。
