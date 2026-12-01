# R31F 复验：W1/W3/W4接受，仅W2两类状态收口

2026-12-01。已读W1 c2e4484、W2 ab91469/9774d13、W3 643d256/5f63c67、W4 6bfbceb/b4aa289
及其报告。现网仍R30K，本轮没有构建/导入镜像、部署、迁移、NAS写入或工作区生命周期操作。

## 已通过并接受的部分

- 上轮所有中央目标首次整链复测全部通过：实际W1→Policy、Policy实际响应→Portal、公共
  Home/旧decision三项、4PV预绑定、CLI计时/未知/磁盘三项。
- W1原7测试通过；中央producer-boundaries 3/3通过，延迟sleep时CPU约0.099vCPU正确。
- Runtime 3个边界子例及原公共卷目标通过；4PV claimRef均准确。公共NAS本地preflight测试通过。
  这是清单检查，真实CSI/Namespace/NAS目录权限/只读挂载仍须现场验证，不以READY冒充可用。
- 模板CLI复制与W1文件逐字一致；中央实际提取安装段/保留PATH的语句，在临时目录以普通用户
  执行，验证已有image-tools目录仍先于系统Python、workspace-status可运行、卷/owner/CPU数据正确。
  固定/tmp安装路径仅在此合成测试重定向，不触真实Home/Agent。
- Portal原3+上轮4+本轮2个异步目标=9/9通过；新目标确认隐藏后旧请求不能盖过恢复可见后的
  新响应，以及切账号后旧Promise不会显示。合流中央同样9/9通过，类型检查exit0。
- W3启动分段与谨慎结论保持接受，不为测速重启现有B工作区或调Longhorn锁恢复。

W1/W3/W4的明确产品/报告提交已挑入中央至5cef473；中央Runtime/CLI启动/Portal/类型复核通过。
未覆盖W4原3份未跟踪旧测试。没有把源码接受写成已上线。

## W2剩余：只修两类状态

首轮旧目标全绿后，新增实际W1样本的5个输入发现：

1. 官方collected_at过期5分钟时，outer为stale，但CPU/内存/磁盘仍跟着producer自报fresh；
   对合法数据需要合成采样年龄与各子源状态，保原数字与时间。GPU合法行也应这样处理。
2. gpus_status=mismatch/unknown未规范化；fresh空集合、fresh无效行也未将集合变unavailable。
   前端按契约可能误显示未分配GPU。只输出契约none/fresh/stale/unavailable，none须真的已确认
   0卡；非法集合/行清不可信数据，不能拿空数组当0卡。

上轮5s、平坦格式、缺build/Agent、无效源、零limit、旧build目标仍通过，未要求重做它们。
W2公共claim服务端配置已看到源码接线，不返工此路径。W2产品暂未合入中央。

新增目标复现（无真实库、无skip）：

```bash
python3 scripts/review/r31-review.py --part policy --w2 /home/jay1an/coder/worktrees/w2-round6-auth-evidence
```

当前新增过期1项、GPU状态4输入均失败；其余原目标通过。随机库和PG子进程已清理。
证据target/review-r31-chain/policy.log；其它已过证据producer-boundaries.json、portal.log、
runtime.log、nas-binding-probe.json、startup-stage.json，均为合成/临时数据。

## 下一步与范围

只发原W2的R31G-W2-effective-status.md。W1/W3/W4关闭本轮，原W5等W2通过并合流后再接一次
定向验收；不新增worker或自动发消息。当前没有新的sudo步骤或发布包，不重启用户工作区。
保持旧NFS、NAS备份、配额、个人文件和兼容路由。Git做本地提交，未推送main。
