# R21Q：真实跨节点RWX基础测试通过

2026-11-25 00:10 SGT。用户明确确认执行独立1GiB测试阶段；统筹执行，无新worker、下载、宿主sudo或真实账号/数据库变更。

## 实测结果

- 新建隔离namespace lab-longhorn-rwx-test、rwx-test PVC、NetworkPolicy及两个测试Pod，共5对象。PVC实际Bound，ReadWriteMany、1GiB、Retain。
- rwx-a在t4-01，rwx-b在t4-02，均实际UID/GID 31001，非root。单副本在t4-01 /data/longhorn，share-manager在t4-02；control及系统盘不作副本。
- a写入并fsync，b读回并写另一文件，a读回b的内容；双向实际文件I/O通过。
- 完全删除a后，b仍能读两个旧文件并fsync写入第三个文件。
- 按原清单重建a，新Pod UID不同，PVC UID/PV不变；a实际读回全部三个文件。
- 结束删除两个测试Pod；保留本次PVC/PV和三文件。旧CPU工作区仍Ready，NAS备份目标仍available=true。

## 保留资源

- Namespace：lab-longhorn-rwx-test
- PVC：rwx-test；UID 8bbefab3-e54c-4d43-ba1a-829e03c1e66c
- PV/Longhorn Volume：pvc-8bbefab3-e54c-4d43-ba1a-829e03c1e66c
- 文件：from-a.txt、from-b.txt、while-a-stopped.txt

证据在target/prepare-longhorn-r21q-rwx-smoke/：result.json、read-write.json、initial-pods.json、recreated-pod.json、claim.json、volume-observation.json、events.json。result为passed，非客户端模拟。试验卷暂保留1GiB供后续容量/备份恢复，不泛删namespace或用户卷。

## 边界与后续

本轮只证明真实CSI/RWX跨节点和计算容器生命周期下的数据保留。尚未验证平台跨用户授权、写满/扩容、NAS实际备份恢复、Coder Home申请/初始化接线与IDE/GPU。现有用户Home未切换，新Policy/Runtime/Portal版本未部署；下一阶段先验容量/扩容与备份恢复，再接门户/工作区。无额外SHA或旧全矩阵门槛。
