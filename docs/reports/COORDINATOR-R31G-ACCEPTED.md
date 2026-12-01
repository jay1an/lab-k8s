# R31G 修复已通过，完整源码交原W5定向验收

2026-12-01。此前未发W5提示词，因为W2的过期/GPU状态尚未收口，不让W5验不完整版本。
现已读W2 657f1bb/56cf997并独立复测通过。

## 冻结源码

完整产品ref：`15efad4501f321c968d0503776fa39289139d746`，中央仓库
`/home/jay1an/coder/development`，原integration/review-round6-closeout分支。
W1/W3/W4原已接受；W2本轮7个明确提交挑入中央，最终产品feff2d4，报告15efad4。
后续本轮协调文档提交不改产品，不推送或擅自更新GitHub main。

## 统筹实际复测

- W2在原工作树的中央PG目标全部pass，包括新增过期1项及GPU异常4输入；无skip。
- 合流完整中央后再次运行r31-review，实际W1→Policy HTTP→Portal链全部通过。
- Portal 9/9（包含乱序/隐藏恢复、账号切换），Runtime 3边界与原公共卷目标通过，
  4PV准确预绑定；模板CLI实际安装段执行且保留镜像PATH，脚本与W1一致。
- CPU实际计时/非法值/磁盘已用三个中央目标3/3通过；配置解析目标实际通过。
- 私有回环PG随机库和进程均已清理；无生产账号/Secret、业务库或集群写。

复现：

```bash
python3 scripts/review/r31-review.py \
  --w1 /home/jay1an/coder/development --w2 /home/jay1an/coder/development \
  --w3 /home/jay1an/coder/development --w4 /home/jay1an/coder/development
```

证据为本机target/review-r31-chain的policy/runtime/portal日志、producer-boundaries.json、
nas-binding-probe.json、startup-stage.json；不提交临时身份/测试数据。

## 下一步

现在只发原W5：`docs/coordination/workers/R31H-W5-integrated-acceptance.md`。
无需等待W1–W4，也无需新开worker或用户sudo。W5独立审实际生产者/接口/页面与公共批准链，
交docs/reports/W5-R31H.md；本轮不再要求其它worker返工。

本轮只完成源码集成验收，尚未构建/导入/发布R31，不操作NAS或启停用户工作区。
W5通过后统筹准备部署/模板候选；真实NAS只读挂载、GPU及用户旧工作区更新仍在联合窗口核实。
