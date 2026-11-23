# R16M 两方修复通过，Runtime 两项与剩余验收收尾

2026-11-23（新加坡）。已读 W1 `2817c38`（产品 `3c719ae`）、W2 `f8e0a49`（产品 `88bed50`）和中央 W5-R16M.md（含后续回归更新）。W3 仍 `8e8cc05`。只检查本轮相关源码和增量目标，未合产品或变更现网。

## W1/W2 本轮任务接受

独立运行：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --suite lifecycle --storage-ref 2817c38 --policy-ref f8e0a49 --runtime-ref 8e8cc05
```

最终证据 `target/review-ssd-native/run-67251f4d/`，2个Python目标及2个Go目标全部通过，无skip：

- 用户 manifest.json、二进制和空目录实际恢复通过；
- 同秒备份/失败立即重试产生不同代次，旧新数据可分别恢复；
- created12:00 → actual completed12:01 → received12:02 的有效时间线中，最近成功时间正确为12:01；
- node01原生循环不租node02任务，后者仍PENDING/attempt0。

W1同任务重放、受控scope及W2实际SQL修改已核对。**上轮三个缺陷关闭，W1/W2暂停新实现。** 不重派同样问题。

本机原55432合成PG已停止，第一次运行在创建测试库前失败，不能算产品失败或通过。本次用缓存PG16工具在自有0700新目录初始化独立PG，供上述随机测试库使用；测试库最终DROP、自己的PG最终正常停止。没有打开旧数据库、启动历史门户或访问真实集群。工具为 `/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin`，动态库在同包 `usr/lib/x86_64-linux-gnu`。

## Runtime 两项失败独立确认

新增 [Runtime增量入口](../../scripts/review/run-ssd-runtime-lifecycle.py)，不需数据库、只归档指定源码和明确fake Kube/Policy：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-runtime-lifecycle.py --runtime-ref 8e8cc05
```

证据 `target/review-ssd-runtime/run-17fbd8fd/`，编译成功，2个目标实际失败：

1. **安全初建中断无法续建。** 真Controller先写PV，再注入一次PVC写入503；把实际写出的、owner/space/source匹配且无旧claimRef UID的新PV作为后续GET结果。第二次Reconcile仍报 `ssd volume is half-created: pv=true pvc=false`，没有补PVC。
2. **合法Bound卷增长被自身前置检查拦住。** 同owner/source/实例的32MiB Bound基线先通过，再提高目标到48MiB，Reconcile在写增长请求前报 `existing ssd claim capacity 33554432 is below the desired 50331648`。因此完整扩容尚不能宣称实现。

W5原half-created fixture已有旧claimRef UID、且通过人工删PV后才“恢复”；不能据此放宽所有半创建对象。新目标来自真实初建写入，无旧PVC实例，明确区分可恢复初建与被旧实例占用/来源不符的Retain卷。W3修复必须保持后者拒绝。扩容测试只证明控制器被卡，fake PATCH不能证明真实Kubernetes/CSI支持相同更新，实盘能力仍留联合验证。

## W5 的进展与未完成范围

接受其已提供的双用户Controller创建/Bound/双flag观察进展，以及实际Handler的单活动任务、旧lease/revision拒绝等有限证据。其续租测试时钟未推进，lease_until没有延长，报告也明确未证。完整扩容、停止/删除工作区后个人卷和文件保留、实际Decide/admit/helper→模板/PodSpec、长任务续租和关闭自动后不再调度仍没有完整结果。现报告混有旧ref等待说明，下一份须按最终ref整理结果，不能继续把“字段存在”当消费者通过。

## 现在的下一步

**只把 [W3生命周期修复](../coordination/workers/R16N-W3-runtime-lifecycle.md) 和 [W5剩余验收](../coordination/workers/R16N-W5-final-consumers.md) 两份同时发送，沿用原worker。** [顺序](../coordination/workers/ROUND16N-RUNTIME-CLOSURE.md)：W5立即做独立消费者/保留/调度租约目标；Runtime两项回归等W3最小新提交，W5最后汇总。W1/W2/W4暂停，不新开worker/分支/工作树或自动消息。

本轮只自有归档/fake/临时文件与随机PG，未root/SSH/kubectl/真实库/Secret/下载/镜像导入/部署。只允许未来核验后的计算/data SSD、排除系统盘，现有Home/用户工作区/旧数据保留。**当前还不能进入真实SSD/NFS部署；完成这些具体目标后再准备实盘窗口。**
