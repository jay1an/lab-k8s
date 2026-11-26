# 原 W2：R23 两处真实接线小修

沿原工作树/分支，在 `9a8354c` 后修；与 W4 **同时开工**，无 W3 前置、无新 worker。
读中央 `contracts/R23-PORTAL-PERSONAL-DISK.md` 与本文件即可，保留此前有效改动。
仅改自己的 Policy/定向测试/报告。无 sudo、真实 API/库/Secret/集群、下载或镜像构建。
当前 a1/a2 正由用户运行，禁止启停、清任务、改预算或个人文件。

## 1. 用官方真实接口完成 metadata 读取

统筹只读实查：你使用的 `/api/v2/workspaces/{id}/agent-metadata` 返回404，
`/workspaceagents/{id}/metadata` 也404。真正的接口是
`GET /api/v2/workspaceagents/{agentID}/watch-metadata`，同一 RO 三 scopes 返回200 SSE。
Agent ID 必须从已核 owner 的 workspace **当前 latest_build.resources[].agents** 取得。
现网首事件形状：

```text
event: data
data: [{"description":{"key":"0_cpu_usage",...},"result":{"value":"0.053/1 cores (5%)","collected_at":"2026-11-26T11:20:08.244856Z","age":6,"error":""}},...]
```

按该真实形状读取 `personal_disk_usage_v1`：`description.key` 与 `result` 同级，
不是顶层 key。读取一个完整 data 事件即关闭 response，不对长连接 io.ReadAll。
复用内部 origin/RO token/禁止 redirect；限制整次 Home 用量读取时间、事件大小和候选数/并发，
不要对100个工作区逐个等待长连接。正确处理 SSE 空行/注释与多行 data、错误事件/超时，
失败只使 disk_usage unavailable，不能让 Home READY 或主 API 卡住。

result.error 非空必须拒绝；payload 数值字段必须实际存在、非 null、整数且范围合法，
不要让缺失 used/available 自动变0；检查 total、used、available 及相互关系、JS安全范围。
保留 owner/workspace/当前 Home volume/schema/collected_at fencing 和120秒 stale。
离线/旧模板不产生 fresh；无缓存 unavailable 即可，不另造后台采集系统。

## 2. 工作区规格必须对应当前 build

现 `resources.go` 不比 build 就把 LatestBinding 的 spec/version 套给当前 workspace，
新 build 失败或改规格后可能展示旧数据。用官方 latest build 参数，或**严格匹配当前
build ID/owner/workspace/template version 的 binding**。证据不足返回 null。
版本来自官方 latest_build.template_version_id；outdated 用官方 workspace.outdated，
缺字段时未知，不能因 reader 丢字段而永远不提供。停止仍可展示配置，不能冒充当前占用。

## 验收与交付

中央 `scripts/review/r23-regressions/run.py policy --source <你的repo>` 现3项真实失败：
真实route/SSE、description/result、error结果拒绝。脚本绝对路径见中央，直接运行即可，
不修改判据；补当前build与旧binding不匹配、outdated真/假/缺失、缺数值、超时/断流、
错owner/volume与stale的少量针对用例。要覆盖生产 coderaccess + Home DTO，不能只测fake。
不重跑旧整库/认证/存储矩阵。先交小ref和**实际生产响应shape**供W4接线，
报告 `docs/reports/W2-R23F.md` 列通过与边界，并修正旧报告不存在的fixture文件名。
