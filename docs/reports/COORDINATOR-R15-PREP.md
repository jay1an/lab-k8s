# R15：CPU现场预检与环境镜像设计

2026-11-18，新加坡时间。用户要求继续CPU试验并增加专用Python/CUDA/IDE/Agent环境、镜像申请与版本管理。当前**设计和四份原worker提示词已完成；新镜像/目录/申请功能尚未实现或上线。CPU准入遇到真实CEL兼容问题，已撤回本轮新增准入对象，等待原W3单独R15A修正。**

## 已完成的现场动作

- 真实刷新两用户Home仍READY/100GiB、Runtime1/1。两计算节点均在Node image inventory列出既有CPU+code-server、JupyterLab和CUDA12.8.1 base，优先复用。
- 复用阶段A实际TLS，证书与运行中Secret一致；以服务名做TLS校验访问实际Runtime Service `/readyz`，200，无跳过验证。
- 生成 `target/prepare-cpu-r15/stage-b/stage-B.yaml`（7对象），检查全部准入selector恰为两个候选owner，server dry-run全部通过。应用仅这7个新对象，没有模板/CPU池/工作区或Home变更。
- 普通Pod实际dry-run复现 `lab-runtime-static-pod` CEL读取缺失hostNetwork字段报错；早先更简化的负例分别被LimitRange/PodSecurity提前拒绝，**未把这些当webhook成功证据**。需要先补正常对象省略默认字段的CEL求值。
- 确认两候选Namespace均无Pod后，仅撤回新建的两个VAP绑定、两VAP和一个webhook configuration（5对象）；保留两个公开CA ConfigMap。此前旧 `coder-workspace-persistent-home` 策略、Runtime/Home/所有旧数据和预算保持。没有CPU模板发布、未开CPU池、没有真实工作区创建。

现场私有证据：`target/prepare-cpu-r15/evidence/{preflight,home-inputs,admission-applied,admission-rolled-back}.json` 和 `admission-server-dryrun.txt` / `admission-webhook-probe.txt`。已将PLAN置blocked、stage-B.yaml移为stage-B.rejected.yaml，避免把已知坏清单当可执行产物。下一轮真实正例仍需实际provisioner身份及合法binding；不能靠manifest dry-run通过宣布创建链通过。

## 新功能方案与派工

设计见 `docs/coordination/IMAGE-ENVIRONMENTS-R15.md`，提示词见 `docs/coordination/workers/ROUND15.md`。沿用原W1–W4，不创建/自动消息其他任务：

- W1：cpu-dev/cuda-dev/pytorch-gpu配方和metadata；固定Codex/Claude/dsh Linux；非root只读+任意UID+NFS持久化；轻量Registry准备；唯一worker受限下载者。
- W2：环境目录/不可变版本、用户仅本人镜像需求、管理员人工审核与发布后端，先交增量OpenAPI供W4，不自动CI。
- W3：首先单独R15A修静态CEL对省略默认字段的处理并交真实API复验材料；之后受控模板/版本接线和CPU生命周期执行包。
- W4：中文环境目录/申请/管理员审核、当前与可更新版本、停止/删除语义。未接后端或未发布镜像不能显示可用。

本机没有下载新镜像或Agent。Mac代理真实HTTPS HEAD已返回200。用户新约束已写进方案/提示词：Mac代理10.0.0.180:7890，合计≤5,000,000 B/s，单一下载队列，所有镜像层/安装脚本内下载也计入；先缓存复用，不并行各限5MB/s。实际socket检查代理端口可达，不把服务器127.0.0.1当Mac。

已核对官方Codex/Claude/DeepSeek/Kubernetes/Distribution文档。DeepSeek采用官方deepseek-ai/deepseek-harness、命令dsh，当前开发者预览；Codex NFS SQLite锁/journal及Claude共享NFS自更新问题必须专门验收。具体新工具/CUDA/PyTorch版本尚未选定或构建，不用官方README中的示例版本冒充已发布版本。

下一步：用户将对应提示词交原worker，W3先交小修，统筹恢复真实CPU验收；其余三人可并行做镜像/契约/页面。worker继续不root/不真实集群库写，不重做Home、旧认证矩阵或整包SHA。
