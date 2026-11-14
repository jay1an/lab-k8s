# W4 R5J：连接服务术语、受控 URL 规则与共同版 LiveApi 验收

日期：2026-11-14（新加坡时间）。分支 **`worker/w4-round5-joint`**，工作树
`/home/jay1an/coder/worktrees/w4-round5-joint`，基线 **`coordination-round5-joint-review-v1` = `5643b62`**。

代码提交 **`f4ef09f`**，本报告随后提交。范围仅 `web/lab-portal/` 与 `docs/reports/W4-R5J.md`。

## 1. 结论

- 普通界面把 `agent_status=connected` 从“Agent 已连接”改为 **“连接服务在线”**，其他状态使用同一术语；
  并明确连接服务负责终端/SSH/应用访问，具体工具状态独立显示。协议枚举未改。
- 链接校验与 W2/W3 对齐：主站 origin 与端口严格匹配；应用只接受 `*.` wildcard 的子域，
  裸 `apps` 域无效，应用端口只能是 443；不再从响应 URL 推导信任根。
- 新增三条新 GET 的真实 LiveApi 回归文件（默认跳过，待最终共同 ref 运行）。
- **真实跨服务仍被 W1/W2 的两个已知问题阻塞**：正常资源快照 503、非法 cursor 返回 503。
  本轮用统筹 `r5-cross-service.py` 的实际 LiveApi 结果记录了这两项，未把失败说成通过。
- 共同 producer 上的 **v1.1 9 项 LiveApi 回归 9/9 通过**（干净隔离库）。

## 2. 术语与产品文案

| 协议值 | 旧文案 | 新文案 |
| --- | --- | --- |
| `connected` | Agent 已连接 | 连接服务在线 |
| `connecting` | Agent 连接中 | 连接服务正在连接 |
| `disconnected` | Agent 未连接 | 连接服务离线 |
| `unknown` | Agent 状态未知 | 连接服务状态未知 |

页面说明：“连接服务负责工作区终端、SSH 与应用访问；具体工具是否可用以各自状态为准。”
每个工具的 `ready/handoff/not_configured/starting/stopped` 仍独立显示；`connected` 不被当作
JupyterLab/VS Code/PTY 已成功。演示横幅继续标注合成数据。

## 3. 受控链接规则（与 W2 一致）

`src/lib/linkPolicy.ts` 只从部署配置读取：

```sh
VITE_CODER_ACCESS_URL=https://coder.lab.internal[:8443]
VITE_CODER_APP_HOSTNAME=*.apps.lab.internal
```

`safeCoderHref` 规则：

- 主站：host 必须相等；端口严格匹配 AccessURL（配置 `:8443` 时**不**接受默认 443；配置无端口时只接受 443/空）。
- 应用：host 必须是 `*.` wildcard 的**子域**，裸 `apps.<域>` 拒绝；应用端口只能是默认 443。
- 配置本身非法（非 https、带凭据/路径/query、app 不是 `*.` 形式）→ 视为未配置，所有外部入口 fail closed。
- 拒绝 `javascript:/data:/file:`、外部域、伪造后缀、userinfo。
- `.invalid` 演示信任根只在 `?mode=fixture` 或测试环境（`MODE=test`）启用，不进入 live 默认。

对应新增/更新测试（`safeLink.test.ts`）：默认端口与显式 8443 的互斥、裸 apps 域、应用 8443、
伪造前缀、外部域、凭据、恶意协议、演示配置仅 fixture。

## 4. 共同版 LiveApi 实际执行

### 4.1 v1.1 九项回归（通过）

- producer：`5643b62` 构建的 `lab-policy`，隔离库 `labpolicy_w4r5j`，fake Coder 18530，API 18531。
- 命令：

```sh
LAB_PORTAL_LIVE_BASE=http://127.0.0.1:18531/api/v2/lab/platform \
LAB_PORTAL_LIVE_MEMBER_TOKEN=member-session-token-w4r4 \
LAB_PORTAL_LIVE_ADMIN_TOKEN=admin-session-token-w4r4 \
LAB_PORTAL_LIVE_ADVANCED_TOKEN=advanced-session-token-w4r4 \
npx vitest run src/tests/live-api.integration.test.ts
```

结果 **9 passed**（干净库首次运行）。重复运行前需重置该隔离库，因为自审批场景会留下 pending 记录，
这是测试状态而非产品失败。

### 4.2 三条新 GET：用实际 LiveApi 跑统筹跨服务 harness

运行 `python3 scripts/review/r5-cross-service.py`（真实 W1 Resources + Policy/隔离 PG + W3 reader，
仅 Kube/Coder 上游为 localhost HTTP 模拟）。`target/review-round5/cross-service/results.json`：

| 场景 | 结果 |
| --- | --- |
| 正常资源快照（实际 LiveApi） | **503**（W1 全局 gpu telemetry `fresh` 但无观测时间，W2 正确拒绝） |
| 本人工作区列表 | 200 |
| running/connected 六种连接 | 200，冻结 schema 通过 |
| 他人工作区 | 404 |
| 无会话资源请求 | 401 |
| 非法短 cursor | **503**（应为 400，W2 cursor 错误映射） |
| 停止后连接 | 200，ready=0 |
| GPU 遥测单独失败 | 200，source unavailable，三个 GET 均成功 |
| CPU `123456789n` | usage=null（应为 124m，W1） |

结论：`/workspaces`、`/workspaces/{id}/connections` 的真实链路已可用；资源快照正常态与 cursor
错误映射仍依赖 W1/W2 本轮修复。W4 不放宽前端/后端校验来绕过。

### 4.3 新增三条新 GET 的回归文件（待最终 ref 执行）

`src/tests/live-resources.integration.test.ts`（默认跳过）覆盖：

- 资源快照完整节点/来源/逐卡；
- 来源部分故障时保留 200，过期来源字段为 null；
- 本人工作区分页与 owner 校验；
- 六种连接唯一、URL 经受控策略校验；
- 他人工作区 404；
- 非法 cursor 400；
- 失效会话 401；
- running→stopped 后无 ready 连接。

运行方式：

```sh
LAB_PORTAL_LIVE_JOINT_BASE=http://127.0.0.1:<port>/api/v2/lab/platform \
LAB_PORTAL_LIVE_MEMBER_TOKEN=... LAB_PORTAL_LIVE_ADMIN_TOKEN=... \
LAB_PORTAL_LIVE_ADVANCED_TOKEN=... \
LAB_PORTAL_LIVE_OTHER_WORKSPACE=<uuid> LAB_PORTAL_LIVE_STOPPED_WORKSPACE=<uuid> \
LAB_PORTAL_LIVE_ACCESS_URL=https://coder.lab.internal \
LAB_PORTAL_LIVE_APP_HOSTNAME='*.apps.lab.internal' \
npx vitest run src/tests/live-resources.integration.test.ts
```

本轮未执行该文件：跨服务 harness 使用自己的临时端口并在结束时清理，不能作为长期
LiveApi 目标；待统筹给出含 W1/W2 修复的最终共同 ref 后运行。

## 5. 检查与产物

| 检查 | 结果 |
| --- | --- |
| `npm run check` | 退出 0 |
| 常规测试 | **44 passed / 17 skipped**（9 个 v1.1 live + 8 个新 GET live 默认跳过）；原 42 项未删，新增 URL 规则与术语断言 |
| 官方 Portal 探针 | `run-r5-probes.py --section portal` → **exit 0** |
| 构建 | 69 modules；JS 328.04 kB（gzip 97.05）、CSS 19.46 kB（gzip 4.56） |
| 构建哈希 | `index-CHgyXLct.js` `74a6d991…6f05`；`index-IjiqZ2Gh.css` `b41cfcf6…3246`；`index.html` `7c5a8fe4…1beb` |
| 跨服务 | 见 4.2；失败两项归 W1/W2，不以 mock 替代 |

## 6. 预览与截图

- 演示预览：`http://127.0.0.1:4185/lab/`（`ssh -N -L 4185:127.0.0.1:4185 jay1an@lab-control-01`），
  仍是明确标注的 fixture 演示，不能当作实时集群。
- 截图已按新术语重拍：`02、03、03b、05、06、07、08、09、10、11、14、15、16、18`；
  其中 `08-workspace-connections.png` 展示“连接服务在线”和工具独立状态。
- **真实链路数据预览暂不可用**：正常资源快照 503（W1），因此没有可给用户看的“真实资源”候选；
  待 W1/W2 修复并给出最终 ref 后，用同一构建接真实 Policy 再提供回环候选预览，并标注
  “评审环境，Kube/Coder 上游模拟”。

## 7. 未执行

- 含 W1/W2 本轮修复的最终共同 ref 上的三条新 GET 成功/拒绝/来源故障实测，以及真实数据截图。
- 真实官方 Coder、PTY/终端、Jupyter WebSocket、桌面 VS Code、SSH、端口预览。
- 真实 Kubernetes/资源服务、集群写、网关/证书、部署、NAS。
- 跨服务 harness 之外的长驻真实候选预览。

## 8. 回滚

回滚 `f4ef09f` 即恢复上一版“Agent”术语与旧链接规则；无数据库/集群/网关变更，
4185 演示可独立停止，不影响其他预览。
