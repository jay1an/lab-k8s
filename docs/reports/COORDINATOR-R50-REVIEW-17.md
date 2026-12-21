# R50 第十七轮验收 · 暂缓合流

2026-12-21。W3 16c9b77a 和 ea3bf658，工作树干净。Runtime go test ./... 和中央 home-exchange17.sh 七个子用例通过。Home/SSD 的重复卷校验已消除，主规则仍检查精确授权。

新增中央 dav18.sh。独立复制 PodSpec，模拟实际调度后的 nodeName，连续三次 Reconcile 后释放 0 次，期望 1 次。额外 initContainer 负例释放 1 次，期望 0 次。模板预指定节点和孤儿拒绝正常。W3 原夹具由三个对象共用 spec 且没有模拟调度。

中央以 python3 -IB scripts/review/r50/dav18_live.py 加 W3 Runtime 绝对目录进行只读回放。取实际绑定及 DAV Deployment、ReplicaSet、Pod 的规格和元数据，未取 Secret 内容。lab-t4-01 上实际对象被识别 2/3，仅在内存去掉 Pod 的 spec.nodeName 后为 3/3。Controller 内共享的 davPodSpecValid 无条件拒绝 nodeName，导致现场常驻 Pod 仍阻断回收。负例为合成测试，未在集群添加容器。

[W3 第十八轮](../coordination/workers/r50-exchange-18/W3.md) 从原分支继续，两轮一起验收。未合流、未部署、未重启工作区。后续要求真实回放 3/3、离线反例及组合准入通过，合流后只更新 Runtime，再继续正式单账号双向读写及停机额度回收。
