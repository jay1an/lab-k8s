# W2：修正式退出配置，验证登录恢复

你是原 W2，沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 和原分支，不新开 worker/分支。保留已有改动，安全合入中央 `coordination-round12-start`。功能由你实现，统筹负责合流和现场验收。

## 已确认的问题

候选已部署：Portal `https://coder-candidate.lab.internal/lab/`，issuer `https://idp-candidate.lab.internal/realms/lab-candidate`，官方 Coder 2.38.7，仅 OIDC，两个新测试身份 IdP 五位密码。NAS/Home/工作区尚未开放。原用户数据和旧停用平台保持。

正式 `/lab/identity-config.json` 只有 issuer/client_id/end_session_endpoint/post_logout_redirect_uri 四字段，缺少前端要求的 schema_version，导致“Coder已退出，但配置版本不支持”，IdP SSO 尚在，用户无法正常切换管理员。

另外，正式 JS 已证实 `trustedIssuer:void 0`。单补 schema_version 仍会被拒绝：缺少可信 issuer 锚点。W4 负责生产构建传入 `VITE_IDP_TRUSTED_ISSUER`；你负责正确的配置 producer 和两边约定。

用户希望快速迭代，做必要功能测试；不重复整包 SHA、不重建完整发布包、不重跑旧认证矩阵。

## 只改这些

`deploy/candidate-config/identity/` 的配置导出/相关必要测试、说明，以及 `docs/reports/W2-R12.md`。不改 W4 前端、不改 W1 资源采集、不改上游 Coder，不重跑或批量修改已有账号。若发现其它调用方会丢字段，在报告列出，由统筹接线。

输出明确的公开配置：

```json
{
  "schema_version": "lab.identity-runtime.v1",
  "issuer": "https://idp-candidate.lab.internal/realms/lab-candidate",
  "client_id": "coder",
  "end_session_endpoint": "https://idp-candidate.lab.internal/realms/lab-candidate/protocol/openid-connect/logout",
  "post_logout_redirect_uri": "https://coder-candidate.lab.internal/lab/signed-out"
}
```

1. 修复 producer，不只手写一份正确样例；生产可信 issuer 来自明确配置，不能让下载的 JSON 自己证明自己可信。不关闭校验，不写 client secret/token。
2. 与 W4 的既有 schema/生产构建契合，给出统筹直接使用的导出命令与环境输入，不做复杂封装。
3. 检查一次性 callback 的使用/恢复：新鲜单标签页登录应成功；旧回调、刷新或另一流程覆盖 state 时必须拒绝且可从门户重新发起。不能取消 state/nonce/Cookie 验证，也不要把用户贴出的 code/state 保存到报告。
4. 提供清楚的“Coder已退出但IdP失败”恢复说明，确保成功退出后再登录会要求账号/密码，能换另一个账号；失败不能显示退出成功。

## 最少必要验证

生成的真实 JSON 经当前前端 validator 验证：缺版本失败、缺可信锚点失败、正确五字段+明确锚点成功；串错issuer/回跳仍失败。可以和 W4 约定同一组输入，不把 mocks 的退出200当成网页完整退出成功。

worker 不 sudo/集群写/真实库写，不读取 live 私有凭据，不启动旧 R7 演示。本机自有最小 fixture 可用，不为这轮重启整套旧实验。短报告说明已测/未测和实际需要 W4/统筹的输入；真实浏览器切换账号由统筹联合验收。
