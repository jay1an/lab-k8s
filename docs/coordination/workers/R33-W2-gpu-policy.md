# 原 W2 R33：单 T4 试点权限和可信登记

沿用原 W2 会话/工作树/分支，不新 worker/代理/自动消息。读中央 `/home/jay1an/coder/development/docs/coordination/R33-GPU-PILOT.md`。中央基线 `4a337f6`；先对照当前中央 GPU 相关代码，复用已合 R15/R31 逻辑，不整体重写系统或把旧分支版本覆盖回去。

**与 W1/W3 同时开始；你优先交小契约，不等镜像。** W3 最终接线要消费你的真实 helper/登记字段，不能仅填一份虚构 map。

## 范围

- 核对现有 Resources 可信库存 → GPU type → pool/模板映射 → 成员预算/Grant → 原子预留/绑定 → helper 输出 → 停止 observation 释放链，找出启用单卡 T4 试点所需的最小输入和真实缺口。已有逻辑能复用就给配置/调用计划，不无故新增同功能 API。
- 只开真实 `tesla-t4-16gb` 整卡试点方案；r22a 为候选，CPU/RAM 原预算保持，拟 1vCPU/2GiB/1GPU。r22b 不自动加 GPU 权限，当前运行工作区保持；A/B UUID 见中央已有报告，但不读取真实用户/库。
- CPU 模板 68050cc3 的 pool/变量保持；GPU 使用独立受控模板登记。早交服务端可信 `gpu_type_id/count/selector/visible/nominal/whole/mixed` 等现有字段及模板版本/pool/预算/批准输入契约，给准确源码/调用点。
- 在 `services/lab-policy/scripts/gpu-pilot-r33/` 交无凭据的输入样例和正常管理员/API 接入计划。真实模板 UUID、版本、Secret 等由统筹创建时回填；不要造示例生产值，也不要因尚未分配真实 UUID 就停止离线开发。
- 不从用户传的 labels/namespace/model 获得授权，不把利用率 0 当空卡，不把 Coder owner 当 Lab 管理员。

## 定向验证

只用自己回环服务/随机 PG/合成资源源，运行现有实际 handler/helper，不直接 SQL 改最终状态来绕过生产路径：

1. 未批准、超预算、未知/过期库存、伪造 owner/type/count 拒绝；批准一张 T4 时正确冻结可信字段。
2. 最后一张卡的两个竞争请求最多成功一个，账本不超卖；同 build 重放不重复扣。
3. 停止不能凭前端按钮提前释放，要经可信 observation；重放不重复退还。补一个当前 CPU/完整 Home admit 正例，保当前分支语义。

优先复用已有目标测试，skip 不计通过；只修复新发现且可复现的缺口。隔离 PG/HTTP 的 GPU 是合成，不声称实卡/集群通过。不重跑身份/NAS/全矩阵/SHA。

无 root/节点/集群/真实库/账号/Secret/工作区操作，不下载，不改 W1/W3/W4 目录，不建真实 Grant/预算/模板，不安装 Tailscale。

先本地小提交契约/调用样例，再交结果，报告 `docs/reports/W2-R33.md`。本地提交，不 push；W3 最终等你的可消费成品，不需要等你结束才开始其它工作。
