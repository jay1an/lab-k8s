# 原 W5 R33K：现在可开始，独立验GPU候选

沿用原W5会话/工作树，不新worker。完整GPU冻结ref **157984982c80f0e5b4789fc78c7eb52926bf1709**，中央仓库`/home/jay1an/coder/development`。安全读取该ref的快照，不覆盖自己/中央未提交改动，不拉取其它worker整段历史。不等R34迁移修完，R34未接受产品不在本候选内。

先读 `docs/reports/COORDINATOR-R34F-REVIEW.md` 的GPU部分（报告在冻结后的说明提交中），以冻结代码/`deploy/candidate-artifacts/r33-gpu-pilot/{candidate-image.json,final.tfvars}` 为验证对象。

实际镜像/资产：

- 已缓存`lab.local/gpu-dev:r33h`，rootless overlay `/home/jay1an/.local/share/containers/storage`；不pull/重建/重新导出18GB镜像。
- OCI `/home/jay1an/coder/target-r33/gpu-dev-r33h.oci.tar`，manifest `sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed`；只读必要metadata，不做全包SHA。
- 最终profile已用真实image引用，r22a，1CPU/2GiB/1T4，models/datasets只读，Jupyter开启，无Scratch。CPU现网模板不变；实际Grant/模板UUID发布/节点导入仍后续联合步骤。

只验新增GPU候选，保持短：

1. 同一镜像UID31011/31012，实际tini/NSS/短用户名/Home写入、默认Python与Notebook解释器都能加载Torch；Jupyter及code-server实际回环HTTP。中央已有smoke可复用，但要检查返回码和HTTP，不以打印文字当成功。只用你自己的fixture Home，清理映射UID文件用rootless unshare，结束回收/wait。
2. 区分DAC不可写与内核只读根。可在现有rootless OCI能力内验证readonly root就做；不可验证就明确列真实Pod必须验证，不把`test ! -w /`说成mount证明，不索要主机root/关只读限制。
3. 真实final.tfvars经Terraform/校验器使用正确镜像、Jupyter capability、批准公共只读目录，最终GPU PodSpec请求/上限为整卡1、可信型号/selector来自helper/Policy，不接受用户自报授权。复用已有实际W2 producer→完整Handler的小目标，不重跑旧库存/身份/存储矩阵。
4. 随包gpu-smoke在无卡环境明确unavailable/exit2；真实CUDA运算/分配卡UUID/停止释放列联合现场，不能用mock当实卡通过。确认模板仍装canonical监控入口，不只依赖旧镜像内的工具副本。

无root/sudo、kubectl/真实节点/账号/库/Secret/NAS/用户目录/工作区动作，不开公网/Tailscale，不下载；自有临时PG允许。只回收自己创建的容器/进程/目录，不扫删共享缓存。禁止代修产品；可写自己的QA。发现问题指具体复现和证据，区分候选产品错误、QA错误与现场未验证。

交 `docs/reports/W5-R33K.md` 与短QA/结果，本地提交不push。结论仅GPU候选可否进入联合试点，不包含旧NAS迁移完成或真实GPU已可用。
