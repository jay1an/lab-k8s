# R31F 统一目标契约（四方按此修订，不再各造fixture形状）

这是统筹对已有 W2 小契约的最小补充，由 W2 落到产品 contracts/r31/HANDOFF.md；W1/W3/W4
可立即按此并行，不必等一个新worker。W2当前契约在：
/home/jay1an/coder/worktrees/w2-round6-auth-evidence/contracts/r31/HANDOFF.md。

## W1/W3 Agent metadata JSON

```json
{
  "schema_version": 1,
  "owner_id": "11111111-1111-4111-8111-111111111111",
  "workspace_id": "33333333-3333-4333-8333-333333333333",
  "pod_name": "synthetic-pod",
  "cpu": {"status":"fresh","limit_vcpu":8,"usage_vcpu":0.1,"usage_percent_of_limit":1.25},
  "memory": {"status":"fresh","limit_bytes":17179869184,"used_bytes":244318208,"includes_cache":true},
  "gpus_status": "none",
  "gpus": [],
  "disk": {"status":"fresh","path":"/home/user","volume":"registered-volume",
           "total_bytes":105607331840,"used_bytes":16777216,"available_bytes":105590554624}
}
```

owner/workspace均顶层；CPU不嵌套usage；GPU始终数组；字节字段是数值bytes，NVIDIA MiB乘1024²。
GPU有效行uuid/model/memory_total_bytes/memory_used_bytes/utilization_percent；无效数值null。
`gpus_status=none`仅在受控预期0且实际可见性确认0时，失败/mismatch必须有独立状态，不能仅空数组。
CPU/内存/盘各子源状态独立，unknown/unlimited/unsupported不冒充fresh；CLI文本能区分无限/未知。
W3提供固定 `WORKSPACE_HOME_VOLUME`、owner/workspace/Pod环境，普通用户不能拿观测当授权。
W1的collected_at可用于本地CLI，但API保官方result.collected_at，绝不以请求时间续期。

## W2公开响应

保现有workspace_id/build_id/agent_id/status/collected_at/source/spec结构，以及CPU平坦字段。
`memory.usage_includes_cache`是公开字段名（与采样器includes_cache作明确映射）。
`gpus`仍数组，补`gpus_status=none|fresh|stale|unavailable`；采样mismatch映射unavailable，
不把超额/未知GPU行当已分配卡展示。0卡与失败由独立状态区分，不能只猜数组长度。
当前build/Agent必须合法存在并与当前官方工作区关联，全部上游查询共用5s预算。
未知/无效子源的数字清空且状态unavailable，保其它有效来源；不让整体fresh覆盖子源故障。

## W2→W3共享卷批准

decision constraints增加`public_volume_claims`，来自服务端受控owner→models/datasets映射，默认空。
普通`volume_claims`不能独自授予models/datasets公共访问。W3的Home及静态检查都须识别已批准
公共claim，引用和所有使用点必须只读；缺新字段的旧decision对公共卷拒绝，普通Home不受影响。
PV claimRef精确预绑定当前owner namespace和固定claim。这里只读访问/models、/datasets，不挂整个NAS。

## 顺序

四份R31F提示词可同时发。W2先交本契约产品版本与批准配置说明；W1交实际脚本JSON；
W3先修NAS/准入，最终同步W1脚本与固定环境；W4先修显示，最后等W2做LiveApi整链。
W5只在四方合流后做定向验收。统筹中央保留失败证据，不让worker改判据遮住错误。
