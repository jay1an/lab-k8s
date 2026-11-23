# R16N 控制器目标通过，自动调度与完整验收仍有缺口

2026-11-23（新加坡）。已读取 W3 `458bf79`（产品 `1a4b053`）与中央 W5-R16N.md。固定 W1 `2817c38`、W2 `f8e0a49`。未合产品、访问现网或部署。

## 本轮已通过

独立复跑 `python3 scripts/review/run-ssd-runtime-lifecycle.py --runtime-ref 458bf79`，证据 `target/review-ssd-runtime/run-41de84ad/`，实际Controller两个目标全部通过：初建PV成功/PVC503后保留PV续建，以及合法Bound卷能进入增长流程、实际容量未够时不Ready。接受这两处控制器修复，不重派原失败。

W5已进一步交付真实Policy Handler + 实际helper + 离线Terraform模板的消费者证据（4个模板目标），以及推进时钟后lease从12:05到12:09的续租目标；按其方法范围接受。provider/Kube/quota/NFS为明确fake，这些不能推为真实集群通过。无SSD旧CPU兼容、完整实际API双用户Controller链和工作区删除后保留个人盘仍未完成。

## 自动调度缺陷独立复现

`DueSSDSyncOwners` 对实际PG16执行时报 SQLSTATE42883：`timestamp with time zone < interval`。源码 `$1 - CASE … interval` 缺少正确时间参数类型处理；自动调度loop会反复记录错误而无法创建任务。

新增共享入口 `--suite scheduler`，只运行资格查询/实际调度loop，不重复旧基本8项或旧备份矩阵：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --suite scheduler --storage-ref 2817c38 --policy-ref f8e0a49 --runtime-ref 458bf79
```

证据 `target/review-ssd-native/run-d904395a/`，编译成功无skip，两个目标实际失败：资格查询精确复现42883；真正 `StartSSDSyncScheduler` loop也不能产生自动任务。测试先由实际API/Runner/Runtime Client开通空间，没有SQL seed SSD Ready。查询修复后同一套还会断言手动/自动单活动、完成任务再关闭、推进30天后loop不再创建任务，避免活动任务掩盖开关失败。

本次使用缓存PG16在自己的新0700目录启动独立PG，随机库最终DROP、自有PG最终停止；无旧库或系统服务改动。

## 扩容的部署配置仍未接通

W3如实说明：提供了可选StorageClass `lab-ssd` YAML，但实际 `project.ssdObjects` 仍为PV/PVC输出 `storageClassName:""`；候选kustomization也未引用这份可选产物。两个Controller假API目标通过只能证明逻辑可前进，**不能把现有产物称为可在集群上完成扩容**。

下一步是W3补上新SSD空间的实际类配置/渲染/依赖链与能力检查，保持已有空类卷/Retain/Home不被自动改写或迁移，测试未观察到增长仍不Ready。真实CSI/Kubernetes能力与内核限额仍在后续联合验证。本文不基于空文件或fake PATCH200宣告扩容可用。

## 下一轮的具体范围

现在原W2/W3/W5三份可以同时发，见 [R16P安排](../coordination/workers/ROUND16P-FINAL-GAPS.md)：

- W2只修调度SQL与实际loop，保持已过同步元数据/时间和claim；
- W3只补扩容所需的可部署配置链，不重做已过控制器两项；
- W5先补实际API生成双用户链、停止/删除一个工作区保留个人空间，以及一条旧CPU兼容。调度最终目标等W2新ref，扩容相关配置/Controller合验等W3新ref。

W5报告已明确这些尚未执行，不把“需要完整observation fixture但还没构造”当外部阻塞；要求从现成workspace/observation/admit测试复用最小证据，逐项完成。W1/W4暂停，不新worker/工作树/自动消息。

尚不能进入实际SSD/NFS部署。当前仅自有QA/文档与临时合成PG，无root/SSH/kubectl/真实库/Secret/下载/镜像导入/网关/部署；计算/data SSD限定，系统盘、Home、用户工作区和旧数据保留。
