# R5 修订复验：原 24 项通过，共同链路仍有缺口

日期：2026-11-14（新加坡时间）。四份 `W<n>-R5F.md` 已直接读取，七个提交已合到 `integration/review-round5`，产品合成点 **`f68492e`**。统筹只合成、编写验收证据与指导，没有代写产品修复；main 和 worker 原分支保留，未执行 root、集群写或现网迁移/部署。

## 收件与通过项

| 来源 | 原提交 | 复验结果 |
| --- | --- | --- |
| W1 | `4c2bf84`、`5e8124d` | 原 9 项全部通过，二进制已移出 Git，gofmt、Go test/vet 通过 |
| W2 | `6488064`、`c9412b9` | 原 5 项通过，生产构造器已接线；Policy 使用独立 PG schema 全模块 test/vet 通过 |
| W3 | `efc4646` | 原 5 项通过，默认/注入 client 的重定向边界、健康状态与规范 URL 已修；实际 adapter 已接入公开 API |
| W4 | `0017bae`、`8ea7d88` | 原 5 项通过，常规 42 项、类型/契约/fixture/构建通过；9 个 v1.1 live 在本次 npm check 中仍默认跳过 |

`python3 scripts/review/run-r5-probes.py` 三组退出 0，原 **24 项全部通过**。临时探针与普通测试不能同时在同一模块运行；首次并行造成 Resources vet 的临时测试文件被删除，随后已按正确顺序重跑该模块及 Policy，全套 test/vet 退出 0，这不是产品失败。

W2 对统筹旧探针只适配 Server 的公开 origin/wildcard 配置构造，断言未削弱。冻结 v1.1/v1.2 schema 均未修改。

另用独立浏览器新页面检查当前4185：桌面过期场景不再出现“最新”，显示数据过期/未知；390px工作区展开六项连接，body无水平溢出。两页 lang=zh-CN、title=实验室门户。DOM记录/截图在 `target/review-round5/r5f-browser.json`、`r5f-*.png`；普通用户仍看到 `Agent 已连接`，术语修订交W4，不在统筹侧代改。

## 真正共同链路的独立复验

新增 `scripts/review/r5-cross-service.py`，执行的是：

`实际 Lab Resources 二进制 → 实际 Lab Policy/生产构造器 → 实际 coderaccess → 实际 Portal LiveApi`

准确的数据方向：Kubernetes/遥测 HTTP 模拟 → Lab Resources → Policy → LiveApi；Coder HTTP 模拟 → coderaccess/Policy → LiveApi。PostgreSQL 是回环测试服务上的新随机数据库，脚本结束后删除。只模拟最上游 Kube/Coder，**没有用固定 JSON 替代 Lab Resources**。启动端口随机且仅回环，脚本清理自身进程/数据库；未触碰 4185 或现网。

实际执行后的最终结果在 `target/review-round5/cross-service/results.json`：

| 场景 | 预期 | 实际 |
| --- | --- | --- |
| 全部源健康、逐卡样本完整，资源快照 | 200 | **503** |
| 本人工作区列表 | 200 | 200 |
| running 且 agent connected，六种连接能力 | 200 | 200，冻结 schema/format 校验通过 |
| 另一个 owner 的工作区连接 | 404 | 404 |
| 无会话资源请求 | 401 | 401 |
| 非法短 cursor | 400 | **503** |
| 同一工作区停止后重新读取能力 | 200，ready=0 | 200，ready=0 |
| GPU 遥测源单独失败，保留部分可用数据 | 200、来源 unavailable | 200、来源 unavailable |
| Metrics CPU=`123456789n` | 124m（整数 MilliValue 口径） | **usage=null** |

实际 LiveApi 在正常源情况下复现 resources=503，而 workspace/connections 成功；在显式遥测故障的部分数据情况下三个 GET 均成功。这个反常差异有明确原因：W1 全局 `sources.gpu_telemetry` 返回 `fresh` 却没有 observed_at/fresh_until，W2 的语义校验正确拒绝。关闭遥测后 W1 返回 unavailable/null，反而可通过。不能放宽 W2 以接受“没有观测时间的最新数据”。

W2 自带 `r5-live.py` 驱动了真实 Policy，但其 W1 是固定示例 HTTP fake，且 workspace agents 为空，因此不能覆盖这个真实 producer 接缝或已安装 IDE 场景。它的局部通过不能替代本次共同测试。

## 需要关闭的具体问题

1. **W1：全局来源聚合与 CPU 舍入。** 全局 GPU fresh/stale 时间为 null，导致正常请求 503；global metrics 仍以响应时间标 fresh，而不是综合逐节点状态。CPU 解析用 big.Rat.IsInt 拒绝不能恰好整除到 millicore 的纳核值，真实 Metrics Server 通常不是整百万 n。须用匹配 Kubernetes Quantity.MilliValue 的语义，不能拿整数恰好通过的 `125000000n` 代表全覆盖。不得把物理卡清单完整性继续等同于 allocatable 数量。
2. **W2：错误映射与 schema 数字边界。** W3 已按要求返回 `coderaccess.ErrInvalidRequest`，W2 的 mapReaderError 仍只认 NotFound，cursor 被映射为 503。另补三个纯用户态探针，按实际 handler 的 presence→decode→validate 顺序，证明 `cpu_millis:null`、`allocated:{}`、`gpu_cards:null` 仍被接受为 0。代码不能以 Go int 的零值代替冻结契约规定的合法输入。
3. **W4：最终共同 LiveApi 与产品术语。** 状态修订已通过；下一步对同一合成 ref 跑三个新 GET 的成功/拒绝/来源故障，而非继续使用 `4c8253e` 的旧 404 producer。把普通界面 `Agent 已连接` 改为“连接服务在线”，说明具体工具仍有独立状态，协议字段不改。主站/应用的 origin/端口规则再与后端对照，不能接受未配置主站端口或 wildcard 裸域。

W3 无需因上述接缝重新派一整轮开发；本机修订可接受，真实官方 Coder/PTY/Jupyter WebSocket/浏览器及桌面 VS Code/SSH 仍待联合验收，不能把返回 URL 当已连接。

## 新增证据与范围

- `scripts/review/policy-r5f-boundaries_test.go.txt`：三个非法数字结构子场景均失败。运行方式见脚本目录 README；临时测试已经清理。
- `scripts/review/r5-cross-service.py`：当前退出 1，失败为上表资源正常态、cursor 和非整毫核 CPU；结果保存在 target，旧 24 项仍全过。
- 跨服务 harness 首次把 Policy 的纯文本 healthz 当 JSON 解析，已纠正并重跑；该临时 harness 问题不计为产品缺陷。随机数据库及自身进程已清理。
- 当前 4185 是 W4 中文演示，仍不能当实时硬件/真实 IDE 证据。用户截图中的 agent connected 也是演示状态。

下一起点为 **`coordination-round5-joint-review-v1`**，包含本次七个提交与验收/指导；它不是通过或部署标签。按 `docs/coordination/workers/ROUND5-JOINT.md` 只补 W1/W2 接缝，W4 做共同客户端验收与术语修订，继续原 worker，不新增。root、集群写、正式数据库、TLS/网关/部署和 NAS 均未执行现场变更。
