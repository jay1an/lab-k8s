# 原 W4：三处显示状态保护

沿原工作树/分支，在 `c689eef` 后修，可与W2同时做；原4项中央回归已通过，保留成果。
仅自己的Portal/定向测试/报告，不连真实服务/账号/Secret/集群，不启停workspace，不新worker。

只补原要求的状态分支：

1. `HomeCard.tsx` 在status=unavailable时仍直接使用disk.used/available/total画条。
   unavailable一律隐藏残留用量/百分比、显示未知或暂未采集；stale可显示旧值但标旧。
2. `NewRequestPage.tsx` 新早返回只判断cpu&&!needsApproval，**关闭/缺失CPU池也会显示可直接用**。
   先核池存在且open；关闭显示服务端原因且无创建引导。保留Home未READY提示、正常其它池
   的选择/申请入口，不要因早返回把这些状态分支吞掉。
3. 同一引导仍把usage/reserved缺失当0。来源未知/缺字段，CPU/内存已占与剩余显示未知，
   不画假0；总预算有证据仍可显示。不改额度或调用POST。

中央入口：
`python3 /home/jay1an/coder/development/scripts/review/r23-regressions/run.py portal --source <你的repo>`
现4过/3失败，分别为unavailable残值、关闭CPU池、未知占用。修好后相关类型/生产构建检查；
不重复旧全矩阵。上一轮尚缺未知409/有效幂等回放的两项小用例，补在需审批场景验证，
不能把所有409当成功。交 `docs/reports/W4-R23G.md`，只报告实际实现/执行过的内容。
