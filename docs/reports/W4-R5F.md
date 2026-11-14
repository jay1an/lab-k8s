# W4 第五轮修订：过期、失效与重试状态

日期：2026-11-14（新加坡时间）。分支 **`worker/w4-round5-fixes`**，工作树
`/home/jay1an/coder/worktrees/w4-round5-fixes`，基线 **`coordination-round5-review-v1` = `087bf3a`**。

代码提交 **`0017bae`**，本报告随后提交。范围仅 `web/lab-portal/` 与 `docs/reports/W4-R5F.md`。

## 1. 结论

统筹的 5 项 Portal 验收场景全部关闭：

```
python3 scripts/review/run-r5-probes.py --section portal
portal: exit 0; 5 passed
```

同时完成六项状态/文案修订：真实新鲜度判定、401/403 清理、连接缓存失效、真正的重试与分页、
受控链接配置、`index.html` 与产品文案。原有 42 项常规测试通过，9 项 v1.1 LiveApi 回归在干净
隔离库上 **9/9** 通过。v1.2 三条新接口在当前 producer 仍是 404，真实联调待统筹合成 ref。

## 2. 交付

| 项目 | 内容 |
| --- | --- |
| 分支 / 工作树 | `worker/w4-round5-fixes` / `/home/jay1an/coder/worktrees/w4-round5-fixes` |
| 代码提交 | `0017bae` |
| 预览 | 回环 **4185**：`npm run preview:demo` |
| 截图 | `screenshots/01–18`（新增 15–18 为失效状态） |
| 检查 | `npm run check` 退出 0；官方 portal 探针退出 0；v1.1 live 9/9 |

## 3. 五项验收修复

### 3.1 过期不是横幅，而是真实状态

- `useResourceSnapshot` 新增本地时钟：每 10 秒、后台回前台、刷新完成时更新。
- `effectiveStatus(source, now)`：来源自称 `fresh` 但 `now > fresh_until` 即为 `stale`；
  `fresh_until` 缺失视为 `unknown`。**不会用每次渲染的当前时间延长旧样本**。
- 全局（汇总）、节点、逐卡分别判定：
  - allocations 过期 → 已分配/余量显示“未知”；
  - metrics 过期 → 实际使用显示“未知”；
  - GPU 遥测过期 → 显存占用/利用率/分配状态显示“未知”，`gpu_devices_complete` 视为不完整；
  - inventory 过期 → 容量/节点计数/型号显示“未知”。
- 保留的上次数据只用于“最近一次成功更新”、观测时间与“数据过期”标签，不再出现“最新”。
- 截图 `15-resources-expired`、`16-resources-refresh-failed` 可复验。

### 3.2 会话/账号失效清理

- `PortalProvider` 用受保护代理包住 API：任一请求 401 → 清空 `me`、进入“会话已过期”页，
  页面树卸载，列表/连接缓存随组件销毁。
- `useAsync` 在 401/403 时清空 `data`；5xx/网络错误可保留历史数据但显示错误。
- 账号切换（`me.subject.coder_user_id` 变化）会重置工作区列表与连接缓存。
- 截图 `17-workspaces-session-expired`：列表首次成功、刷新 401 后旧工作区消失。

### 3.3 连接缓存失效

- 每个工作区卡片的连接缓存绑定
  `status | agent_status | owner_id | observed_at`；任一变化立即清空并收起连接。
- 连接读取后以**本次读取时间**计算 60 秒有效期；过期时隐藏所有入口，提供“重新读取”。
- 列表刷新确认 `stopped` 后，旧的“打开”链接不再出现（截图 18）。
- 清除动作只影响展示，不伪造 Coder 侧状态。

### 3.4 真正重试与分页

- 连接错误时 `ErrorState` 的“重试”调用 `loadConnections()` 重新请求，**不再只是收起卡片**；
  展开/收起与重试是两个独立动作。
- 工作区列表读取 `next_cursor`，提供“加载更多”，按 id 去重；分页过程中 401 清空，
  切账号取消耗并重置，不会串号。
- 探针断言 `getWorkspaceConnections` 第二次调用、`next_cursor` 出现“加载更多”。

### 3.5 受控链接配置

- 新文件 `src/lib/linkPolicy.ts`：正式环境只从
  `VITE_CODER_ACCESS_URL` 与 `VITE_CODER_APP_HOSTNAME` 读取信任根。
- `safeCoderHref(href, policy)`：
  - 仅 https，拒绝凭据与 `javascript:/data:/file:`；
  - 主机必须等于主站，或匹配 app wildcard 的子域；
  - 端口必须是 443 或主站显式配置的端口；
  - 不再从响应 URL 推导 apps 域，也不再 `safeCoderHref(coder_url, coder_url)` 自证。
- 未配置时返回 `null`（fail closed）；`.invalid` 演示信任根只在 `?mode=fixture` 或测试环境使用，
  不进入 live 默认。
- 与 ROUND5-FIXES 建议一致；W2/W3 使用同一公开值（W2：`LAB_POLICY_CODER_ACCESS_URL` /
  `LAB_POLICY_CODER_APP_HOSTNAME`，W3：`Config.AccessURL/AppHostname`）。

## 4. 中文与产品文案

- `index.html`：`lang="zh-CN"`，title“实验室门户”。
- 工作区页去掉“本页不代理/不会建立会话”等实现说明，改为一句“仅当服务端确认可用并通过安全
  检查时才显示入口”，并如实说明 Coder 官方页面可能仍为英文。
- 交接类连接按工具给出具体下一步：桌面 VS Code 在 Coder 工作区页选择 VS Code Desktop 并按
  客户端提示登录；端口预览在 Coder 工作区页打开 Ports。移除了每行重复的同一段说明。
- 节点角色说明只使用受控中文映射，不再把后端 `role_note`（可能是英文）放进主文案。
- 保留演示/评审横幅、真实错误、未开放功能（Scratch、Premium）说明。

## 5. 测试与证据

| 检查 | 结果 |
| --- | --- |
| `npm run check` | 退出 0 |
| 常规测试 | **42 passed**（format 4、client 7、safeLink 4、fixtures 6、overview 7、resources 4、workspaces 4、portal-state 6）；9 项 live 默认跳过 |
| 官方探针 | `run-r5-probes.py --section portal` → **5 passed，exit 0** |
| v1.1 LiveApi | **9/9 passed**，对 18521（`4c8253e` 构建的 lab-policy、干净库 `labpolicy_w4r5`、fake Coder 18520） |
| 构建 | 69 modules；JS 327.63 kB（gzip 96.88）、CSS 19.46 kB（gzip 4.56） |
| 构建哈希 | `index-B-8LIYOI.js` `80d9ea7b…7e9b`；`index-IjiqZ2Gh.css` `b41cfcf6…3246`；`index.html` `43b493a8…ac67` |
| 探针日志 | `target/review-round5/portal-regressions.log`（工作树内，未提交） |

新增正式测试 `src/tests/portal-state.test.tsx` 覆盖：过期+刷新失败、分页入口、重试重新请求、
401 清理、stopped 后连接失效、连接成功后重新读取。旧的安全场景（恶意 href、自审批、advanced
无管理入口、live 不回退）全部保留。

## 6. 截图与预览

预览：`http://127.0.0.1:4185/lab/`（本机 `ssh -N -L 4185:127.0.0.1:4185 jay1an@lab-control-01`）。

新增/重拍：

```
15-resources-expired.png                  过期：数据过期、当前值未知
16-resources-refresh-failed.png           过期 + 刷新失败：保留历史横幅，无“最新”
17-workspaces-session-expired.png         刷新 401：旧工作区清空，进入会话过期
18-workspaces-stopped-after-refresh.png   刷新确认 stopped：旧连接入口消失
```

演示场景新增：`scenario=expired|expired-failing|session|stopped`，用于复现上述状态；
页面顶部始终标注“演示模式：合成数据”。

## 7. 未执行与依赖

- **v1.2 真实接口仍未实现**：当前 producer 对 `/resources/snapshot`、`/workspaces` 返回 404。
  请统筹在 W2 完成接线后给出共同 ref；届时将用同一 LiveApi 走三个新 GET 的真实 HTTP，
  覆盖来源失败、跨用户 404、停止/未安装状态，并重拍真实数据截图。
- 真实 Coder 会话/工作区、PTY、Jupyter WebSocket、桌面 VS Code、SSH、端口预览未验证；
  截图中 URL 为 `.invalid` 合成数据，不能作为连接验收证据。
- 真实 Kubernetes/Metrics/GPU 遥测、集群写、网关/证书/部署仍待联合验收。
- 390px 已截图；未在真实触摸设备上做焦点/手势验收。

## 8. 回滚

回滚该提交即可恢复上一版页面逻辑；本提交不含数据库迁移、集群对象或网关配置，不影响后端与其他预览。
