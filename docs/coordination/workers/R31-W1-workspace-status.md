# 原 W1 R31：工作区视角的只读资源工具

沿用原工作树/分支，不新开 worker。共同已验收产品基线 ee26138（Policy R30K 已上线）；安全同步中央所需产品，保留未提交改动。先读 AGENTS.md、docs/coordination/WORKSPACE-OBSERVABILITY-NAS-R31.md 和本提示词。仅改负责目录，不改其他 worker 产品；顺带本地 Git 提交，不推 main、不部署。root/主机/集群写留统筹与用户，禁止为测试启停现有工作区或改个人文件。只跑本轮目标测试，不历史全矩阵/全包 SHA；下载先复用缓存和可信镜像源，代理最后，合计限速 5 MB/s。

## 任务与边界

你负责 deploy/workspace-observability-r31/ 下的轻量采样脚本/命令、打包说明及针对性测试；不要改 main.tf、Policy、Portal 或现有 observer。
现网 cgroup v2：cpu.max=800000 100000（8 vCPU），memory.max=17179869184（16Gi），cpuset=0-27；cpuset 总数不是 CPU 时间额度。普通 top/lscpu 的宿主总量不能充作容器额度。现有 coder stat cpu/mem 已正确容器感知，可复用经验证的官方能力，不加不存在的 --container 标志。

交付非 root 的 workspace-status（文本/JSON，允许 --watch）。读当前容器 cgroup，给 CPU 限额、两次计数差分的实际 vCPU/相对限额百分比、内存 memory.current/limit（含缓存口径须注明）、可信 Home 路径 statvfs。无上限/未识别层级/缺文件报 unknown 或 unlimited，不退回宿主内存和核数冒充限制；现网 v2 先做准，v1可明确 unsupported。CPU 单次累计值不可当瞬时用量，不能发起负载测试或遍历用户目录。
GPU 只枚举本容器可见设备，输出 UUID/型号/显存总量/已用/利用率；预期卡数来自受控模板但只作显示核对。CPU 0 卡与 GPU 工具缺失/故障要区分，不能访问宿主设备/socket、固定 NVIDIA_VISIBLE_DEVICES=all 或回退全节点遥测。多一张卡/UUID集合不符给明确异常，别静默展示全部。不会在本轮宣称真实 GPU 分配已通过。

## 与 W2/W3 接线

先交 schema_version=1 的 workspace_runtime_v1 样例和脚本调用说明；语义见统筹方案。包含 cpu、memory、gpus、disk 的独立状态/单位；owner/workspace/pod 标识由 W3 受控模板注入，原采样时间由 Coder metadata collected_at 保留。可见信息仅用于观测，不能充当准入凭据。
W3 在模板引用你的脚本和 CLI，负责 PATH/镜像或模板启动接线；不要同时改模板或擅自发布镜像。优先沿用现有 Python，不下载新基础镜像。本轮 CLI 在普通终端应可直接调用，别要求用户寻找 /tmp/coder.<随机>/coder。
测试至少覆盖分数CPU限额、计数差分/重置、内存无限、缺 GPU/0 GPU/多卡冲突、Home路径不存在。合成边界即可，不 root/集群写。

提交代码及 docs/reports/W1-R31.md（ref、调用方式、字段示例、测试与未执行项）。可以立即开始；尽早把固定接口放在报告中，最终 W2/W3 消费等你。
