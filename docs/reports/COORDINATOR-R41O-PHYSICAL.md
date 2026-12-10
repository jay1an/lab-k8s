# R41O 单卡到期实卡验收

测试源码为固定版 `6f58085` 加 W2 `21b7466`、`6f419e3`、`fb7cf10`，以及 W3 `5d7acc7`、`dca56ec`、`60605ae`。产物及原始证据在中央 `target/review-r41o.6slNp3Xw/`。

## 权限复测

- 使用实际 Policy 二进制与回环 PostgreSQL 启动。缺失、完全为空、仅空格、仅分隔符、非法 UUID、全零 UUID、多账号七种配置均退出 1。一个合法账号时启动，候选接口返回 200。见 `startup-results.log`。
- 隔离数据库中的两个账号均有有效候选。试点凭据只列本人候选，核验本人返回 200，核验另一账号返回 403。普通 Runtime 的 `desired-state`、`active-pods`、`observations` 对试点凭据均返回 403。直接给 handler 空范围或多账号时，两个到期接口均返回 403。共享 Runtime 仍可看到两份候选。见 `policy-http.log`。

## 现场方式

使用独立回环官方 Coder v2.38.7、实际 Policy 进程、两份临时 PostgreSQL 和一个专用 Kubernetes 命名空间。Terraform 以该命名空间内的试点服务账号启动两份真实 GPU Pod。各自运行 CUDA 探针确认一张物理 T4。试点服务账号只能读取本命名空间的 Pod，不能删除 Pod，也不能读取其他命名空间的 Pod。试点 Coder 写凭据属于专用普通账号。

在试点账本用实际 Coder 工作区和构建 ID 登记两条预留，A 使用一张基础卡，B 使用一张临时卡。临时授权通过 Policy 的申请和审批逻辑产生，有效 65 秒，使用真实时钟。试点探针运行同一版本的 Runtime `expiry.Processor`、Policy HTTP 客户端、官方 Coder stop 客户端和 `KubeObserver`。预留由验收脚本接线，现场范围为真实到期停止、Pod 与卡归还，生产模板的准入接线、共享 Runtime 的账本回收和用户个人盘未在本轮操作。

## 实卡结果

在 `lab-t4-02` 两次执行同一场景。两次均通过 Coder 构建记录、Pod UID 和 CUDA 复测确认只停止 B，A 继续运行。第一次停止后的逐卡样本未赶上清理前的窗口，第二次保留 A 直到采集确认。

| 2026-12-11 新加坡时间 | 观测 |
| --- | --- |
| 到期前 | A 与 B 的 Pod 均运行，CUDA 探针各通过一次，GPU UUID 不同。 |
| 02:45:30 | 临时授权到期，只给 B 提交一次官方 stop。B 进入停止中，A 的 stop 数为 0。 |
| 02:45:35 | Kubernetes 确认 B 的 Pod 已退出，B 才进入已停止。Coder 停止构建完成，工作区记录仍可读。 |
| 02:45:38 | 逐卡采集确认 B 的 T4 未分配，A 的 T4 仍已分配。A 的原 start build、Pod UID 和 GPU UUID 均未变。 |

证据为 `physical-first-pass.log`、`physical-trial.log`、`physical-expiry.log` 与 `physical-rbac.json`。试点结束后清理了命名空间并销毁临时 PostgreSQL，02:46:08 的采集确认四张 T4 均未分配。现网 Policy、Coder、Portal 和共享 Runtime 沿用原部署。
