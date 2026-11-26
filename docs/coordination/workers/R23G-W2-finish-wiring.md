# 原 W2：接上真实调用、超时和数值校验

沿原工作树/分支，在 `af673f4` 后修；与W4同时开工。范围仍是原R23，不开新设计/worker。
只改Policy及定向测试/报告；不sudo/真实API/库/Secret/集群/镜像/下载，不操作运行a1/a2。

原3个中央回归已过，但以下上一轮要求尚未落实：

1. `httpapi/resources.go` **没有调用** `WorkspaceBuildInfoOwn`，仍不比较build直接套
   LatestBinding。请真正接入生产handler：版本/outdated取官方当前证据，binding spec只在
   owner/workspace/current build/version严格相符时展示；缺证据null。新增方法和改fake不算接线。
   补“旧binding + 新官方build/版本”的真实handler负例，及outdated真/假/缺失；正常/stopped
   配置正例保留。用已有随机PG测试设施跑这几个用例，明确是否执行，不能把skip写成通过。
2. `coder_meta.go` 的3秒ctx在 `c.http.Do(req)` **之后**创建，req与body读取不受它控制。
   中央静默流实测等5秒才退出。把deadline绑定到真正发出的请求，覆盖等headers/读body；
   Home整次采集也要有总体deadline/候选上限，避免100工作区串行等；超时只降级用量。
   SSE既限单行也限累计事件字节，错误事件不能当普通data，最终关闭response。
3. `disk_usage.go` 仍用非指针int64直接Unmarshal，缺失/null used、缺available仍变0且fresh。
   明确检查三个字段实际存在且非null整数、JS安全范围、used+available<=total等关系，
   不足就unavailable/null；保留正常值、owner/workspace/volume和时间fencing。

中央入口（不改判据）：
`python3 /home/jay1an/coder/development/scripts/review/r23-regressions/run.py policy --source <你的repo>`
现在原3项过；静默超时与5个数值负例失败，正常数值正例过。日志在中央target/review-r23。
只跑这些、上述handler少量用例及相关编译检查，不跑旧全矩阵。报告 `W2-R23G.md`，
逐项给**实际调用位置/执行结果**；报告中“已经接入、数字完整”须与最终源码一致。
