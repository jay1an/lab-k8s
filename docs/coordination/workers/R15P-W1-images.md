# 原W1：CPU工具镜像交接与CUDA候选

继续原 `/home/jay1an/coder/worktrees/w1-platform-storage`、原分支。你的CPU工具r15k镜像及wrapper已由W5补完双UID/只读根与退出码断言，不重做整包SHA、不覆盖旧归档、不重复下载Node/Agent工具。

## 现状与输入

- CPU网络已由统筹跑通：真实Coder Agent ready、官方SSH、网页终端与VS Code Web均通过。新模板已有可信LAB_WORKSPACE_ID，Home/NSS/CA已现场验证。
- 线上仍用原缓存VSCode CPU镜像8b4e536d…；你的完整工具镜像尚未导入两台计算节点，不能称Codex/Claude/dsh已在用户工作区上线。
- 读中央非私有 `docs/coordination/evidence/R15N/gpu-image-facts.json`。CPU归档 `/home/jay1an/coder/target-r15k/cpu-dev.oci.tar`；manifest `sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76`，config a72ab3cd…。目标镜像名统一 `lab.local/cpu-dev@<manifest>`。
- 计算节点lab-t4-01/02，各2张T4；allocatable不是空闲保证。驱动版本目前尚未获得，统筹已请用户执行只读nvidia-smi，拿到后更新上述输入，不能凭T4型号猜CUDA版本。

## 交付

1. 为两计算节点准备**小型操作交接**：复用已构建OCI，提供用户终端一次导入脚本、准确image_ref、文件名/路径、实际命令和回读结果。导入只写当前节点镜像缓存，不重启/删除Pod，不清共享镜像。默认预检不执行，--execute才导入；仅支持已知Linux amd64及这一份镜像。验证小index/manifest/config足够，不再为1.7GB旧包重算全SHA。脚本不运行sudo，不含密码/Token；最后由用户终端sudo执行。
2. 先交给统筹/W3一个非敏感handoff：镜像ref、PATH、Python/Jupyter/VSCode/各CLI路径、模板startup对NSS/CA/只读Home的要求、LAB_WORKSPACE_ID及持久化约定。W3拿到此样例即可做profile，不用等你的CUDA工作完成。
3. 清点既有CUDA/PyTorch镜像、wheel和缓存；真实驱动信息到位后，按官方NVIDIA/PyTorch资料选择兼容T4的固定版本，准备CUDA开发环境候选。未拿到驱动时先交缓存和配方方案，**不下载大CUDA层**。不要只换FROM就称完成：实际运行工具/导入依赖，保留非root/只读根/空Home的约束。新产物新目录，不覆盖r15k CPU镜像。
4. Codex/Claude/DeepSeek Harness Linux沿用已有固定工具，凭据不进镜像；普通用户系统依赖通过镜像申请更新，用户已有Pod不自动热改。无GPU的本机smoke不能声称真实CUDA推理通过。

下载约束继续有效：先缓存；新下载仅Mac代理10.0.0.180:7890、一条统一队列、总量<=5,000,000字节/秒，共享绝对锁 `/home/jay1an/coder/development/target/image-download.lock`；所有OCI层/子安装器一起限速，不能并发各5MB。缺少可执行限速或驱动证据就先报告，不绕过。

交 `docs/reports/W1-R15P.md`。无root/kubectl/真实库/Secret/个人Home/节点SSH/镜像导入/网关或NAS写；不新worker/自动消息。不改W2/W3/W4目录，实现范围只在自己的镜像/交接材料。
