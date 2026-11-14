# W3：官方 Coder 工作区与原生连接适配

你实现第五轮 W3，统筹指导和验收。无需旧聊天。先读 `/home/jay1an/coder/development/docs/coordination/workers/ROUND5.md` 及共享材料，从 `coordination-round5-v1` 使用独立 worktree/分支 `worker/w3-round5`。旧 R4 成果已包含，不沿旧 worker 分支开发，不新开 worker/子代理。

独占范围：新增 `services/lab-policy/internal/coderaccess/`、`deploy/coder-pilot/workspace/`、`docs/design/CODER-ACCESS-R5.md` 与 `docs/reports/W3-R5.md`。不要改 Policy 命令入口/httpapi/coder 原有包/go.mod、Runtime、Portal、共享契约。需要新依赖或公用配置时写建议，由 W2/统筹接线。

## 目标与调研

官方 Coder 保留 Server/Agent/CLI、PTY、SSH、应用代理、桌面 IDE 登录流程；Lab Portal 提供本人工作区的中文入口。**不拆原生协议、不 fork Coder、不另写 WebSocket 终端或把上游页面 iframe 进 Portal。**

先核对固定 v2.38.7 的本地源码/已有产物和实际模板，不按最新文档直接升级。只读参考源码可见 `/home/jay1an/coder/development/target/review-round1/coder/`，若当前 worktree 没有 target，引用该绝对路径，不复制进 Git。重点读 `site/src/modules/apps/apps.ts`、`site/src/utils/terminal.ts`、`site/src/utils/portForward.ts`、codersdk 中 workspace/agent/app 类型和 API。在线官方资料见共享契约文档，当前在线文档版本可能不同，要写出差异。

现有主模板已经包含可选 `coder_app.jupyterlab`（loopback 18888、subdomain=true、share=owner）和 `coder_app.vscode_web`（code-server loopback 13337、路径代理、share=owner）。终端/桌面 VS Code/SSH 是原生 Agent 入口。先复用，不要另加外露 NodePort、0.0.0.0 无保护 IDE、公开 share。

## 必须实现

1. 在独占新包中实现 `contracts/R5-RESOURCES-ACCESS.md` 冻结的 `WorkspaceAccessReader` 两个方法，提供可构造的实际 HTTP reader，输出符合新增 OpenAPI 的过滤 JSON。W2 注入并最终接线；你只交 constructor/config 说明，不修改 W2 文件。用现有官方 API 只读账号获取必要信息，每次按 W2 已核验的 immutable owner ID 验证返回对象；列表筛选不是唯一授权，逐项 owner_id 再核验。服务凭据始终只在后端。
2. 返回工作区名称、官方 URL、规范化工作区状态、观测时间及 agent 状态；不能把尚未运行的 build 标为 Running，也不能因 agent 连接就认为所有 IDE 均健康。列表/详情分页、超时和不存在正确区分。
3. 为本人工作区返回六种连接：网页终端、JupyterLab、浏览器 VS Code、桌面 VS Code、SSH、端口预览。每项有契约定义的能力状态、原因、access_mode 和 href/command。对 stopped/starting/Agent disconnected、IDE 未配置、health 未就绪/失败分别准确返回；未配置不能给假链接，多个 agent 必须明确选择或交回官方页面。
4. 网页终端/浏览器应用复用固定版本官方 URL 与认证/代理。链接只基于后台核验对象及受控公开 access URL、wildcard app hostname；内部 API URL 与对外 URL 分开。逐组件编码，拒绝恶意 slug/host/外部 app/重定向，不能根据用户提交参数构造任意目标。公开响应不得含会话 token、bearer、内部地址或私有路径。
5. 桌面 VS Code 特别注意：官方深链包含动态登录/短期凭据流程，不能把 `$SESSION_TOKEN` 或后端服务 token 拼给浏览器，也不能复制长期 Cookie。先验证可安全复用的一键流程；若固定版本没有可安全调用的公开交接接口，使用官方工作区页的明确 `coder_handoff`，页面文案说明“前往 Coder 连接”，并写清尚需用户在原生页点击哪一步。不得谎称已经从 Portal 一键连上桌面 VS Code。
6. SSH 用已验证、无需把 token 放命令里的官方 CLI 方式；命令参数正确转义，页面只复制命令，不启动宿主 shell。端口预览仍仅 owner 可访问，复用官方认证，不能替换为节点 IP 直连。
7. 只有发现主模板影响连接的实际缺陷才改模板，保留可信 gate、build/reservation/revision、UID/GID、持久 Home、受限 Pod 和停止确认释放语义；不要为了连接绕过 R4 的安全约束。每处模板修改运行 fmt/validate 和已有 gate 计划回归。

## 证据与验收

用实际 HTTP client + httptest Coder API 响应覆盖 owner 不符、分页、不同状态、多个 agent、缺失/坏 health、恶意 URL/slug、超时和 token 泄漏。验证六种连接输出满足统一 schema。写兼容矩阵，区分“源码核对 / HTTP 模拟通过 / 官方候选待实测”；模拟无法证明实际 PTY、IDE、浏览器登录和 WebSocket 已成功。

现场清单必须包括：终端输入/缩放/断线重连；JupyterLab 保存、内核 WebSocket、停止重启后 Notebook 仍在 Home；浏览器 VS Code 打开 Home/终端；Mac 桌面 VS Code 插件安装、登录、远端目录；SSH 与 owner 端口预览；跨用户拒绝；TLS/CA/DNS/wildcard/代理回跳。root/证书/网关/集群部署一律只写方案，留给联合验收，不能借现网工作区执行未经授权的改动。

先交适配包和 constructor/配置要求，供统筹合成后由 W2 完成生产接线。最终在共同 ref 复验 API。交 `docs/design/CODER-ACCESS-R5.md`、`docs/reports/W3-R5.md` 和提交，精确标明真正实现的直达入口、安全交接入口及未执行项。
