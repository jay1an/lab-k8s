# 仅原 W2 R31G：收口过期与 GPU 异常状态

沿用原树/分支。先读中央 docs/reports/COORDINATOR-R31F-REVIEW.md。你的 ab91469/9774d13 已读；
上轮所有目标现在都已通过，真实W1 flat产出→真实handler也通了。W1/W3/W4已验收合流至中央
5cef473；W2本轮源码尚未合入中央。只修下面两类状态，不返工公共claim配置、契约结构、
5s预算、身份、配额、NAS/Runtime/Portal或CLI。不要root/部署/启停工作区/写真实数据/开新worker。

## 1. 样本过期必须传到各子源

新增中央目标 age-applies-to-every-valid-source：实际W1 JSON自报各子源fresh，但官方metadata
collected_at已5分钟前。你现在仅outer.status=stale，cpu/memory/disk仍fresh，前端会同时显示
历史总览和实时CPU。GPU有效集合/行也应服从相同采样年龄。
在数值/子源状态有效后，按官方采样年龄与子源状态合成最终状态：任一stale则stale；不能把
unavailable/unknown提升为fresh。保原数值及原collected_at，别删历史、伪造0或请求时续期。

## 2. GPU状态收敛到公开契约

新增中央gpu-mismatch-is-unavailable的4输入均失败：mismatch、unknown、fresh但数组为空、
fresh但行内显存used>total。现在mismatch/unknown原样透传，非法行只置行unavailable而集合
还fresh，UI空数组可能误说“已核对0卡”。
只输出none/fresh/stale/unavailable；none仅已确认0卡且数组确实空。未知/mismatch/不支持/
非法集合/非法行按unavailable处理并清掉不可信数值与不该显示的卡；不要把空数组猜成none。
有效GPU状态及行同样按官方时间过期，不用节点全卡兜底，不新增GPU授权能力。

## 复现与交付

中央 /home/jay1an/coder/development：

```bash
python3 scripts/review/r31-review.py --part policy --w2 <你的工作树>
```

私有随机PG，不用真实账号。旧目标都须保持通过；新增1个过期目标+4个GPU状态目标通过，
保collected_at、有效历史数值和各子源独立状态。只跑受影响目标，不重跑历史矩阵/全包SHA。
改workspace_usage.go及必要小测试，交本地commit和docs/reports/W2-R31G.md；不推main/构建/部署。
修后统筹复测合流，再交原W5一次定向验收。其他worker本轮不再动作，不需要sudo。
