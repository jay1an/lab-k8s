# 原 W2 R31：本人工作区运行用量接口与固定契约

沿用原工作树/分支，不新开 worker。共同已验收产品基线 ee26138（Policy R30K 已上线）；安全同步中央所需产品，保留未提交改动。先读 AGENTS.md、docs/coordination/WORKSPACE-OBSERVABILITY-NAS-R31.md 和本提示词。仅改负责目录，不改其他 worker 产品；顺带本地 Git 提交，不推 main、不部署。root/主机/集群写留统筹与用户，禁止为测试启停现有工作区或改个人文件。只跑本轮目标测试，不历史全矩阵/全包 SHA；下载先复用缓存和可信镜像源，代理最后，合计限速 5 MB/s。

## 负责范围

只动 Policy、相关 additive 公共契约及针对性测试。现有 /me.home R30K 和磁盘观测算法已接通，不返工迁移/配额/注册/身份。无新数据库表优先。
新增本人工作区只读用量接口（优先 /api/v2/lab/platform/workspaces/{id}/usage，与现有 /workspaces 路由一致），提供配置规格与运行观测，数据来自官方 Coder 当前 build/Agent 的受控 workspace_runtime_v1 metadata；保留精确 owner/workspace/当前 build/Agent 绑定和原 collected_at。不能拿同 owner 的另一工作区、旧 build 或整个节点统计充数；未知字段为 null，fresh/stale/unavailable 要清楚。

先提交小的契约/合成样例，便于 W1/W3/W4 同时推进：cpu.limit_vcpu/usage_vcpu/usage_percent_of_limit；memory.limit_bytes/used_bytes（current含缓存口径）、gpus 的 UUID/model/memory_total_bytes/memory_used_bytes/utilization_percent；disk 的 path/volume/total/used/available，独立状态。外层采样时间、来源和 build/Agent 关联。指标缺失不改变配置额度；真实 GPU 授权不基于可被用户进程改写的 metadata。
不做工作区列表的 N 次远程查询；展开/可见卡按需读取，整次上游预算不超过既有5s，候选有上限，读取只用既有 RO token。停止/离线/换 build 时正确失效或带原时间显示历史，不为每次请求伪造时间。本人404/跨用户404或既有隐藏规则、匿名401；管理员查看他人只走现有独立授权，不能把管理员读取当本人。

## 磁盘/公共 NAS 接线

现场 B PVC/文件系统已100Gi，新 /me.home Agent样本已约98.4Gi总/98.3Gi可用；旧1.9Gi是历史样本。扩容容量与历史几何不一致的UI归W4；接口继续保留原样本/时间，不扣除旧0B算出“当前可用100Gi”，不删历史观测。
公共 NAS 只能使用服务端固定批准的 datasets/models PVC；若现有Constraints.VolumeClaims缺登记入口，和W3约定最小共享卷注册配置后补接，绝不接受用户/模板自报任意claim或NAS路径作为授权。保持其它用户Home、备份目录禁止。发布与真实注册由统筹做。

在自有随机PG/合成Coder上验证同一账号两工作区不串样、换build拒旧Agent、超时保留原时间/无样本unknown、跨用户拒绝、CPU池0卡与采集故障区分、共享claim只允许服务端列表。不能对真实库/账号写入。

提交产品和 docs/reports/W2-R31.md，注明契约先交及最终与W1样本联调。可立即开始契约和fixture；最终整链验收等W1/W3真实格式，不自己发起部署。
