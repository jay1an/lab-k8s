# 第五轮统筹验收：需要修订，尚未通过

验收日期：2026-11-14（新加坡时间）。用户要求统筹只指导与验收，实现继续由现有 W1–W4 完成。本轮未新开/派送任何 worker 会话，也未代写产品修复。

## 收件与评审基线

已直接读取四个工作目录的报告、代码和提交，工作区均干净。四方成果导入独立 `integration/review-round5`，原 worker 分支及 main 保留；产品提交合成点 **`1fd6b8a`**。追加本报告、复现探针和修订提示词后以 **`coordination-round5-review-v1`** 供后续开发；这是评审输入，不是验收通过或上线标签。

| Worker | 来源分支/提交 | 导入结果 |
| --- | --- | --- |
| W1 | `worker/w1-round5`，`84e8280`、`68a5871` | 新增 Lab Resources、离线清单与报告 |
| W2 | `worker/w2-round5`，`f52f1d9` | 三条公开接口、W1 client；W3 仍未接线 |
| W3 | `worker/w3-round5`，`09b374e`、`2d62c1a` | Coder 只读工作区/连接适配及设计文档 |
| W4 | `worker/w4-round5`，`fa3a187`、`fd3d696` | 中文 Portal、资源/工作区页和演示截图 |

## 实际通过的复验

- `services/lab-resources`：`go test -count=1 ./...`、`go vet ./...` 退出 0；gofmt 另发现 5 个文件未格式化，交 W1 修订。
- `services/lab-policy`：使用原本机测试 PostgreSQL 的**独立随机 schema**，`go test -count=1 ./...`、`go vet ./...` 退出 0，包含 W3 新包、W2 新 HTTP 测试及旧策略/存储/helper 回归。没有连接或迁移现网数据库。
- Portal `npm run check` 退出 0：旧/新契约、fixture、类型、35 项常规测试和构建通过。9 项 v1.1 live 测试在本次命令中按默认跳过，不能把它们算成本次已通过的 LiveApi 验收。
- 独立使用真实浏览器新页面检查 4185 的中文演示：1440px 资源页、390px 资源页及展开六项连接的工作区页。三页 body 均无水平溢出；六连接确实渲染，演示横幅明确。截图和 DOM 记录在忽略的 `target/review-round5/`，非现场实时数据。

布局与主要中文信息可以让用户先看，但 `index.html` 仍 `lang=en`、title=Lab Portal，工作区说明还出现 raw `ready` 等实现文案，不能称已完成全部中文/无障碍验收。

## 阻止本轮通过的发现

以下均有代码定位；标有探针的行为已独立复现。详见修订提示词，不要求统筹代修。

| 归属 | 已确认现象 | 影响与修订方向 |
| --- | --- | --- |
| W1 | `125000000n` 解析失败；sidecar+init 少算 250m；两个 resize 应为 5000m 却算 3000m | 常见 Metrics Server CPU 不可读，节点已分配量不可靠；复用匹配版本的官方 Quantity/requests 算法 |
| W1 | 原 collector 输出 `Allocated/Unallocated`，新服务仅接受小写 | 正常逐卡分配变为 unknown；按真实 producer 转换，不改 fake 冒充兼容 |
| W1 | 一小时前 metrics 仍 fresh，observed_at 被换成响应时间 | 旧用量被冒充实时；使用来源原始时间，过期置 unknown/null |
| W1 | Node 有 continue 仍完整成功，Pods `{}` 变成占用 0；只看到两卡中的一卡仍 complete | 部分/错误输入被当完整空闲资源；完整性校验与失败降级 |
| W2 | `main.go` 未注入 Workspaces，也没读取/设置 CoderPublicHost | 不是共同 ref 已有 W3 包就自动接线；W2 须完成 production wiring |
| W2 | 严格 decoder 只拒绝未知字段，不拒绝缺失必填；缺 capacity 成 0，负 CPU 也通过 | 输出不满足冻结 schema，可能把未知伪造成资源数字 |
| W2/W3/W4 | W3 文档的 `*.apps.lab.internal` 被 W2 的 `*.coder.lab.internal` 校验拒绝；W4 又自行推导 apps 域并拒绝所有非 443 端口 | 三方没有同一套受控主站/应用域/端口配置；不能让合法 JupyterLab 地址导致整条连接接口 503 |
| W3 | 默认 HTTP client 跟随 302，将 Coder-Session-Token 发送到另一个测试服务 | **使用纯合成 token 复现**，没有真实凭据泄露；必须禁止携凭据重定向并限定配置 |
| W3 | health=disabled 误作未安装，未知 health 反而 ready；缺失列表 `{}` 被当成功空列表 | 原生状态解读错误；disabled 表示未设置健康检查，不代表应用不存在 |
| W3 | 丢弃上游 subdomain_name，自拼另一种子域；报告把 React `/:username` 误读为不能带 @ | 应按原生构造函数/字段和完整调用链核对；**尚未证明四段别名必定 404**，规范 URL 场景仍未满足 |
| W4 | 快照过期且刷新失败后仍显示“最新”；401 后旧工作区仍在；刷新确认 stopped 后旧“打开”链接仍可点 | 缓存及连接状态未随过期/会话/生命周期失效 |
| W4 | next_cursor 被忽略；连接错误的“重试”只收起卡片，不再请求 | 超过首 20 项的工作区不可访问，重试无效 |

另外 W1 提交了约 9.8 MB 的构建二进制，应由 W1 移出 Git 并防止再提交；其 API Server egress 只按 kube-system namespace 放行，不能据此保证 hostNetwork/真实 API endpoint 可达，需补离线配置说明并留现场验证。

## 独立失败证据

新增 4 份 `scripts/review/*r5-regressions*.txt`，共 **24 个验收场景**（W1 9、W2 5、W3 5、W4 5）。对当前合成点用 `python3 scripts/review/run-r5-probes.py` 执行，三个分组均退出 1，24 项均未满足；**不是 24 个独立缺陷，也不影响原测试通过的事实**。

探针只创建临时测试文件，结束后清理，未改产品源码；Go 探针不需要数据库，资源/Coder 上游仅 localhost httptest；Portal 使用真实 React 组件和可控测试 provider，不执行外部连接。日志在 `target/review-round5/{resources,policy,portal}-regressions.log`。脚本拒绝覆盖既有测试文件。

W2 域名兼容探针是当前两个模块配置的复现；修复新增显式 wildcard/origin 配置后须调整测试构造器来提供同一受控配置，**不得把合法应用目标改成拒绝预期**。W3 规范子域探针表示未遵从上游 canonical 字段，不把模拟链接当成已验证的真实 404。

## 用户可先看的页面

4185 是 W4 的**中文演示**，含虚构节点/资源和 T4/A100 样例，不是现有集群的实时状态，按钮也不能证明终端/IDE 已连通：

- `/lab/resources?mode=fixture&persona=basic`
- `/lab/workspaces?mode=fixture&persona=basic`

用户本机可用 `ssh -N -L 4185:127.0.0.1:4185 jay1an@lab-control-01` 转发后访问 `http://127.0.0.1:4185`。本轮检查时服务正在运行。原 4182 本轮探测未响应，未关闭/重启它，也不能让用户继续将其视作可用的新页面。

## 下一步

继续现有四个 worker，使用 [R5 修订总说明](../coordination/workers/ROUND5-FIXES.md) 和四份 `R5F-W<n>-*.md`，从共同评审标签开修订分支。W1/W3 修 producer，W2 同时完成生产接线/验证，W4 修缓存/重试/中文；可以并行。统筹再收提交后给共同 ref 做实际跨服务 LiveApi 验收，不接受各自旧基线 mock 替代。

没有执行 root、宿主机管理、集群写、现网迁移/部署、网关或证书变更。真实官方 Coder、PTY/Jupyter WebSocket、桌面 VS Code/SSH、真实资源及 NAS 仍待用户和统筹联合验收。
