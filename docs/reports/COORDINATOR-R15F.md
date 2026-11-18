# R15F：CPU修订通过，单镜像待终端导入；其他功能继续分阶段

2026-11-18，新加坡时间。已读取四worker新提交并合入中央QA。**W3的CPU修正通过，可以独立推进现有镜像的CPU试验；新环境镜像/型号授权/门户管理仍未整体通过，不把这些作为CPU的等待条件。**

## 已复验

- W3 `1b01148/13a8fed→e8c6240/adfa4ae`：Runtime Go所有包通过，包含中央UPDATE四子例与旧身份伪造负例；原节点UPDATE可用，CREATE钉节点/UPDATE换节点仍拒绝。离线Terraform test 8/8，包括真实Deployment image随目录选择及非法选项拒绝。目录例子点号问题已修。
- W2 `814d9e8/cf3f36c→84f218b/0c58eaf`：原R15两用例及中央串行幂等/虚假模板引用两用例4/4，独立随机库运行，无skip，结束DROP。发布增加官方template version与template关联读回，但尚未完整核对image与发布状态在启动门的关系。
- W4仅合原提交中的五份前端变更（避免其提交夹带中央其他目录），为 `b5959a4`；报告 `54337f3`。类型检查、中央三个App回归与原两个fixture测试5/5，说明丢失/必填/正常服务假未接入已修。尚未统一客户端/完成版本管理和型号申请，报告明确未完成。
- W1 `b6ea3c2→9a920c0`：底座事实修正、缺工件失败关闭；但仍没有实际新镜像。固定dsh要求Node>=24.9，而Dockerfile/构建脚本仍为Node22.20且未安装dsh，缺包是已授权任务的一部分，不是需要新增root批准的前提。

## 新发现的同一幂等问题：并发重试

单独新增中央 `TestCoordinatorR15ConcurrentImageRequestRetry`。普通快插入时可串行化碰巧通过；在仅测试随机schema中用100ms BEFORE INSERT延迟模拟常见慢请求，8个同身份/同key/同body并发请求实际生成8张申请，失败。源码现在仍是Lookup→执行→Store，且Store失败被忽略，不能保证并发幂等；此回归不是新的业务需求，属于原重复申请问题的完整收口。独立库已DROP，日志 `target/review-r15/policy-r15f-concurrency.log`。不因此阻塞CPU，也不部署这批新后端。

## CPU控制服务包已具体准备

私有包 `/home/jay1an/coder/development/target/prepare-runtime-r15f`，源码产品点54337f3。从该ref归档Runtime源码编译静态amd64 binary，离线复用已接受R10底座替换单binary，没有新下载/重建工作区镜像。实际镜像：

`localhost/lab-runtime@sha256:7266cc33e892cb5301e7d0e7fb5e526bb3425f1f0570670c2af348f9ecd36a5c`

保留65532:65532与原entrypoint；实际binary --help通过。操作入口源码 `deploy/coder-candidate/platform/r14/runtime_update_ops.py`，默认只读预检；单镜像/两owner/现有1副本/控制节点固定检查及真实image patch server dry-run通过。`--phase import --execute`仅用户终端sudo导入一个镜像；之后统筹普通权限activate只换既有Runtime容器image并等两NamespaceReady，不改Home/Policy/Portal/数据库/凭据/网关，不启用准入或模板。

已请用户在终端执行单镜像import，**此记录时等待实际imported.json，不认为已经导入/激活**。不要重复旧Home host/resume或重新初始化账号。收到true及记录后继续activate→有限准入→固定缓存CPU模板→真实创建/停止/删除保Home。CPU无需等新Agent镜像或GPU申请目录完成。

## 剩余任务与发送顺序

本轮不用四人重新一起等待：

1. W3的当前CPU修订关闭，由统筹部署；后续GPU消费等待W2可执行wire再恢复原W3。
2. W1可以立即继续受控下载完整Agent/Node24工件并实际构建，不等W2；仍唯一队列Mac7890合计5MB/s，普通用户隔离构建，不导入节点。
3. W2可以同时先修并发幂等、完成可执行型号申请/Grant/binding/decision契约与后端；已有T4 metadata及合成类型足够实现，不能再次以等待W1真实GPU为由只留schema。
4. W4可同时做既有接口的统一客户端和环境版本管理页；GPU表单最终接线等待W2契约，而不是等W1镜像构建。升级行为按W3已明确的新工作区迁移路径，不声称immutable参数能原地修改。

对应后续入口 `docs/coordination/workers/ROUND15-CONTINUE.md`。不增加worker。当前新模块仅QA，不新增root/集群/真实库写；只有已准备的CPU Runtime import请求在等用户终端执行。
