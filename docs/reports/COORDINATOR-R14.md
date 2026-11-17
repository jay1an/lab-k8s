# R14验收：模块通过，跨服务与故障恢复未通过

2026-11-17，新加坡时间。四方已合流用于QA：W1 07e830c→6f6e9c0；W2 14ff62b/1bae19a→7f2e405/701d9e5；W3 e0cebbf→80e30c5；W4 a4ed363/1d683ab→95b295d/8762cec。**本轮未部署到候选集群或真实候选库，Home仍未READY。**

## 已通过的部分保留

- W1原45项模块测试通过；新扩容正例、已用量/挂载拒绝方向成立。
- W2在评审独立随机数据库中149项通过、0跳过；测试库仅本次明确CREATE成功后登记，完成DROP成功。没有连接候选PG或清理其他库。
- W3原Runtime Go模块通过；publisher许可预检/精确500拒绝/ACL读回/私有CA握手5项通过，上轮发布小修关闭。
- W4类型、5个文件9项目标测试及生产构建通过，保留表单草稿/目标实际分列/处理状态；W4本轮代码验收关闭。**尚未上线R14前端**，需等后端旧记录兼容修复，避免把旧目标误标实际生效。

## W1：3个实际失败与维护权限缺口

新增 `services/lab-storage/tests/test_coordinator_r14_recovery.py`，均使用真实状态机+临时目录，不是物理配额/真实Kube：

1. resize完成后同任务重试，先检查previous与已经更新的quota不等，抛Conflict。丢失回报/租约重领时不能稳定重放完成结果。
2. 重绑删除PVC后，注入创建PVC失败；故障消除后同任务重试却在读取旧claim时NotFound，根本到不了记录的QUOTA_DONE恢复阶段，文件仍在但Home永久不能恢复。
3. 将同名PV的owner label替换为外来UUID，resize仍成功并删除/重建它；维护前只检查名字和Retain，没有完整校验归属/源绑定。

新RBAC文件的Role在数据库namespace `lab-candidate-r8`，不在两个用户Namespace；namespaces是集群资源，Role不提供有效授权；新Role/ClusterRole也缺SA/Bindings接线。实际维护需要范围正确的最小RBAC，而不是让Root复制管理员kubeconfig绕过。

## W2：已有排队记录升级仍把目标当实际

新增 `internal/httpapi/coordinator_r14_legacy_test.go`：构造**与当前线上管理员Home一致形状**的旧记录——PROVISIONING、hard_limit=100Gi目标、enforce=unknown、无UID/GID/project/volume，保留真正pending任务；再执行R14升级迁移并GET /me。

实际仍返回 configured=true、hard_limit=旧100Gi。新创建记录已修复，但升级没有处理旧语义，W4会将其显示为“实际生效上限”。必须清理确定未落实的旧目标语义，并保留预算/任务；不能仅前端隐藏，因为后续后端可能误判为已有Home而派resize。已确认配额/身份的Home不能被清空。

## W3：Home容量在真实wire路径丢失

新增 `internal/controller/coordinator_r14_test.go`，由HTTP协议送入 `quota.home_storage_bytes=64MiB`，走真正Policy client解码→controller→project→记录最终Kube请求。

得到 `persistentvolumeclaims=0`、`requests.storage=0`。原因：只给renderer的desired.Quota加字段，却没加消费者policy.QuotaProjection，也没在desiredUser映射赋值。原测试直接给renderer类型赋值，掩盖了这层丢失。**因此直接部署仍会挡住Home创建。**

完整合成输入实跑新render-runtime/render-publish，两脚本均exit0，但：

- 给了 runtimeImage=`localhost/lab-runtime@sha256:aaa…`，最终Deployment仍是默认 `registry.lab.internal/lab-runtime:0.1.0`，输入未被消费；
- A产物没有serving TLS Secret或对应创建入口；B只有5个admission对象，没有所述公开CA ConfigMap/发布登记执行路径。它们仍是部分渲染器，不能当完整可执行试点包。实际TLS/私有token可由统筹提供，但接线逻辑不能缺失。

合成渲染结果在 `target/review-r14/render/results.json`，未连接集群、未将合成镜像用于部署。

## 复现和后续

- `python3 -m unittest discover -s services/lab-storage/tests -p test_coordinator_r14_recovery.py -v`：3失败；`target/review-r14/storage-recovery.log`。
- `go test ./internal/controller -run TestCoordinatorHomeStorage -count=1`：1失败；`target/review-r14/runtime-wire.log`。
- Policy升级用独立库复现，结果 `target/review-r14/policy-review.json`；149原测试过，新增legacy升级1失败，库已清理。
- `target/review-r14/publisher/publisher-errors.json`：5/5通过，不再重派已过publisher问题。

仅原W1/W2/W3按R14F定点补，W4暂停，不新增worker、不重做整包SHA/完整旧矩阵。保留中央功能回归，不删断言掩盖跨服务问题。只在这些实际阻塞关闭后，才将新存储服务、后端迁移与Runtime放入联合部署窗口；不让用户先root安装已知会卡住的版本。
