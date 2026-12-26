# 工作区与节点资源计算

[工作区准入](../lab-runtime/internal/admission/workload.go)、[运行状态](../lab-runtime/internal/controller/pod_fields.go)和[节点余量](../lab-resources/requests.go)用同一套计算方法。这里只读资源字段。用户身份、权限、授权时长和队列仍由 Policy 管理。

## 新增资源类型前

1. 在[单位解析](quantity.go)明确是否允许分数以及在哪一步取整。CPU 换算为毫核向上取整，内存和磁盘容量必须是整数个字节，独占显卡必须为整卡。支持本集群使用的十进制、二进制、纳核和微核写法。限制输入长度、指数长度和返回值范围，不能用浮点误差近似匹配一块盘。
2. 在[合计](values.go)同时考虑 Pod 内与节点内相加。字段缺省表示没有对应申请，明确给出的值无法解析时应保留错误。节点资源快照遇到错误时丢弃本次占用和归属统计，控制器暂停有问题的工作区的释放判断。
3. 在[启动峰值](pod.go)和[运行中调整](resize.go)检查同一资源的不同阶段。普通初始化步骤顺序运行。常驻辅助容器从启动后开始占用。CPU 和内存分别取同时运行的峰值，整组预算先于额外开销。状态与容器按名称匹配。
4. 更新两边的消费者测试。新增 GPU 型号和计算节点另见[训练硬件契约](../../contracts/training-hardware.md)。

本模块只覆盖平台计量的 CPU、内存、独占显卡以及单独核验的磁盘容量。CPU 精度参考 [Quantity.MilliValue](https://pkg.go.dev/k8s.io/apimachinery/pkg/api/resource#Quantity.MilliValue)，启动顺序和扩缩容参考[集群版本的上游实现](https://github.com/kubernetes/kubernetes/blob/v1.36.6/staging/src/k8s.io/component-helpers/resource/helpers.go)。升级集群时要复查这两组语义。

从仓库根目录运行 `python3 -IB scripts/review/check.py --only runtime resources --race`。三个 Go 模块均从本地读取源码，构建旧版本时只解析当时提交里的 `go.mod`。
