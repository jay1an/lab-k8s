# 原 W2 R28F：仅修总等待期限未覆盖HTTP请求

沿用原树/分支及51d47a4。已读a1a1a44报告；原三个目标测试中央独立通过，新增黑盒10项
9过1失败。精确原因重试、其它拒绝不重试、身份/body一致、一次stdout及SIGTERM取消均过，
不要重写这些逻辑或重跑全平台矩阵。

只修总期限：当前deadline只在收到409后检查；等待到期限结束仍continue发新请求，
请求仅绑定信号ctx和4秒client超时，若迟到200则直接成功。因此“总窗口含请求耗时”未成立。

中央可复现：

```bash
# 先从你的修订源码缓存构建 helper 到私有输出，再跑：
python3 /home/jay1an/coder/development/scripts/review/r28-helper-boundaries.py \
  --binary <你的helper绝对路径>
```

最后用例设置100ms总窗口、首次409、等待到期、下一请求延迟400ms才200；当前结果：
calls=2、elapsed约0.508s、exit=0、stdout成功JSON。应在总期限内取消/结束，非零且无成功JSON。
这是自有回环HTTP与真实helper进程，不访问集群/真实数据。

建议总期限ctx与信号ctx组合、覆盖每次HTTP和等待，并在开始新请求前检查剩余期限；
期限错误给明确中文提示，取消仍及时结束，每请求仍不超过4秒。不要放松精确重试条件、
幂等或旧实例存活保护。补慢响应/期限耗尽边界即可；其它9项不要回退。

只交小提交、更新linux/amd64 helper及docs/reports/W2-R28F.md，不需要重建镜像/其它服务。
真实挂载已由统筹定位：lab-coder-official/lab-platform-runtime → local PV路径
`/data/lab-candidate-r8/runtime-pack`，进程内`/opt/lab/runtime/bin/lab-policy-helper`。
现文件及父目录root:root 0555，manifest.json与SHA256SUMS有既有helper条目，安装由统筹
准备原子替换及只更新对应条目、用户终端sudo；你不写现场/执行sudo，不重算全包审计。
当前blush/Jupyter已正常，不需要为验收启停它。

本轮只有原W2，无其它worker依赖，不新worker/自动消息。源码未合流、现网helper未更新，
不读取真实Secret/账号/数据库/用户目录，不部署；保你自己的既有文件。
