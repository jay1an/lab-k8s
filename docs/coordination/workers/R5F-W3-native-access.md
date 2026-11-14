# W3 修订提示词：凭据隔离与原生 Coder 语义

读取 `/home/jay1an/coder/development/docs/coordination/workers/ROUND5-FIXES.md` 和统筹 R5 报告，从 **`coordination-round5-review-v1`** 使用 `worker/w3-round5-fixes`。独占 `services/lab-policy/internal/coderaccess/` 与自己的连接设计/必要模板；报告 `docs/reports/W3-R5F.md`。不新开 worker/代理、不修改 W2 命令入口/Server。

1. **先修凭据重定向**：统筹用两台 localhost httptest 和纯合成 token，实际证明默认 client 把 `Coder-Session-Token` 发给 302 目标。所有路径（含注入自定义 HTTPClient）须禁止携凭据重定向，不改变调用方共享 client；超时、响应限额及超限检测完整。Config 校验逻辑当前 `scheme != https && host==empty` 有漏洞，须检查内部 URL 的合法 http(s)、absolute、userinfo/query/fragment，公开 AccessURL 必须合法 HTTPS origin；AppHostname/TerminalPath 等配置也需限制。错误不带凭据/内部 URL。
2. **真实应用 health**：固定源码 `site/src/modules/apps/apps.ts` 明确 disabled 表示“模板没有健康检查”，不能报应用未配置；可采用明确官方交接或准确可用状态，但不能说已知未安装。反之缺失/未知 health 当前直接落到 ready，须失败关闭/unknown。hidden、external、command 型应用、share 不为 owner、生命周期/agent 不可用的判断同时保留，不靠忽略安全条件让测试通过。
3. **完整上游响应**：GET /workspaces 返回 `{}` 目前成为成功空列表。检查实际固定 API 的必要结构、count/分页/每对象身份和合法空列表；缺字段/坏结构/超限应报依赖故障。合法 cursor 持续本人查询；非法 cursor 返回可识别输入错误，W2 才能按 400 表达。服务凭据失败仍是依赖故障，不当用户掉线。
4. **按原生 URL 字段构造**：保留并校验官方 app.subdomain_name，按受控 wildcard 构造；固定源码 `coderd/database/db2sdk/db2sdk.go:AppSubdomain` 对普通 app 可省略 agent，而你硬拼了 agent。不要声称四段别名必然无效，也不能忽略 canonical 字段；按真正 producer/官方 UI helper 对照测试。JupyterLab 与 code-server 均检查实际路径/子域逻辑。
5. **纠正路由调研结论**：React `/:username/:workspace/terminal` 是匹配器，不能据此推断 URL 不带 @；`TerminalPage` 显式剥离 @，原生 getTerminalHref 生成 `/@owner/workspace.agent/terminal`。核对完整调用链，用原生规范入口和准确 agent，修改自己的设计/报告；单个无 @ 别名可能可用，仍不能说冻结示例与源码冲突。未经实测不把一个参数化路由当终端验收通过。
6. 桌面 VS Code/端口预览继续安全 `coder_handoff`；SSH 命令无凭据且针对本人；不能拼 `$SESSION_TOKEN` 或输出内部 URL。与 W2 使用相同 AccessURL/AppHostname 配置，保留稳定 constructor，并尽早交其配置说明供 W2 真正接线。

统筹 `coderaccess-r5-regressions_test.go.txt` 5 场景全部失败；转为正式回归并补重定向/配置/限额/未知状态等边界。范围重构时适配测试 helper，不降低断言。报告清楚区分源码核对、HTTP 模拟和待现场，不把模拟返回链接记作 PTY/IDE 已连接。

交补充 commit 和 `W3-R5F.md`。与 W2 在共同 ref 走实际 client/公开 API。root、证书/网关/集群部署及用户真实工作区操作仍只写联合验收计划；不自行执行。
