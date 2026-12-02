# R33 统筹验收：W2 通过，GPU 镜像与模板接线待原 W1/W3 修订

2026-12-02，新加坡时间。用户确认后，已读取三个原工作树报告和实际改动。本轮不导入 GPU 镜像、不开放 GPU 权限、不发布模板或操作用户工作区。

## W2 已接受

原 `33910ef`/`58cfbf9`/`569303b` 已合入中央 `f6cdb9a`/`610f294`/`501b87f`。只有输入说明与新增测试，没有新增生产逻辑，本轮不因此构建 Policy 镜像。

`scripts/review/r33-policy-review.py` 在原 W2 与中央各跑一次，自建回环 PostgreSQL/随机库，三个 suite、五个目标全部真实执行通过，无 skip：

- 最后一张卡并发只允许一个、停止后可重新预留；
- 同 build 重放不重复扣、未知容量拒绝；
- 新增伪造类型/超 count/过期库存拒绝；
- 正常 HTTP 申请/管理员审批，Grant 的 GPU type 正确；
- 真实 helper 的 GPU 对象→字符串字段映射。

随机库和进程已清理，证据 `target/review-r33-policy/`。这几项是独立边界，不将它们说成真实 HTTP→helper→模板→Runtime→GPU 的完整链已经跑通。

统筹在中央输入说明做两处澄清：1CPU/2Gi 是试验工作区规格，不能覆盖已有 CPU/RAM/Home/workspace 预算；仅拟调整试点 GPU allowance。Admit 返回顶层 gpu，Runtime decide 返回 constraints 下扁平 GPU 字段，不是同一个嵌套对象。

## W1 尚未接受

原 `96b9101` 已阅读，未合入。报告明确 Jupyter 因解释器缺失无法启动；模板实际调用 `/opt/jupyterlab/bin/python -m jupyterlab`，只修改 `/usr/local/bin/jupyter` 不足以修复该入口。nss_wrapper/模板固定启动路径尚未验证。

源码目录只有 Dockerfile/README，没有约定的 build/smoke 入口。Dockerfile 只 FROM CUDA base + pip + COPY 两个并未在该目录提供的 Python 文件；报告中的 CPU 工具复制步骤不在可重建配方中。当前镜像靠手工组装，不能由这一份 Dockerfile 重建同样结果。

只读检查 `/home/jay1an/coder/target-r33/gpu-dev.oci.tar` 的小型 OCI 元数据：linux/amd64、USER1000，archive 13,376,040,448 字节，manifest `sha256:f97b176d496d1a2b491b41e9ad6756043ab96949c58c76214bc142e8d0b417c6`；这是有已知缺口的候选标识，不能交给节点导入。没有解包整个 rootfs、全量 SHA 或重传大包。

原 W1 R33F 只补可重建配方、实际 Jupyter/模板启动接口与必要 smoke，复用缓存，不引入新一轮工具升级或镜像瘦身。

## W3 部分通过，配置与实际跨模块接线未完成

原 `680a228`/`4a6c03e` 已阅读，未合入。

- 原完整 Handler GPU 正/负例与原 profile 检查器通过；但 Handler 的 provider 是 fakeProvider，GPU 约束大部分手填，未消费实际 W2 Decide HTTP/StrictProvider。仅证明规则用例，不能当成实际 W2 合作接线。
- `scripts/review/r33-profile-review.py` 使用真实变量定义/默认值和 Terraform console 求值：`gpu_count=1`、`gpu_model=Tesla-T4`，但 **jupyter=false、试点公共 claims=[]**，两个新增目标失败。
- 有 image_catalog 时 Jupyter 取 environment_jupyterlab 映射，旧 enable_jupyterlab 开关不能代替；公共挂载取服务端批准 owner→claims 映射，空 map 不会挂 /models、/datasets。不要改成全局启用或任意用户输入的路径。
- 镜像仍占位是 W1 的正常前置缺失；候选拒绝上线正确，但 W2 资料已到位，不能继续以“等待 W2”代替实际消费和测试。

原 W3 R33F 可立即修配置、可信输入渲染与真实 HTTP/helper/消费者接线；最终镜像引用等 W1 修订成品，不采用上述不完整 OCI。

## 派工顺序和保护范围

**原 W1 与原 W3 两份 R33F 可以同时发送。** W3 先独立修已有缺口，最后等待 W1 成品；W2 无新任务，W4 暂停，W5 等真正可组合的候选合流后再短验。无需新 worker，不自动发消息，不重跑旧矩阵/SHA。

当前 CPU 模板 active 9d821070、现有工作区、24 PVC/原预算/数据不在本轮变更范围。未 root、节点导入、GPU Grant/额度/真实库写、集群/NAS/网关/Tailscale/公网操作。小轮本地提交，不推远端。
