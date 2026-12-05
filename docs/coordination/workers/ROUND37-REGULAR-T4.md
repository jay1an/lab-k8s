# R37 · 受控 T4 日常使用

中央基线 `a653035`。R36 已通过单张物理 T4 的 UUID、归属、隐私和释放验收。当前 Coder 普通成员入口为 `lab-cpu-small`，GPU 池与模板随试点清理。两计算节点各两张 T4，已验证的 GPU 镜像 `lab.local/gpu-dev` 在两节点缓存中。只读逐卡采集使用专用 GID 63001 和本节点只读 PVC，socket 重建后的访问恢复仍需处理。

首批拟启用 `lab-gpu-t4` 与 `gpu-standard`。成员选择已有 CUDA/PyTorch 环境，按型号申请整卡，由管理员审批并受现有配额约束，首批单工作区上限一张。试验使用一个获批测试身份及一个未获批对照，正式开放人群在发布窗口决定。已有 CPU 路径按当前额度运行。

W1、W2、W3 可以同时开始。W3 先准备模板，最终池与权限映射依赖 W2 的输入。W2/W3 合流后先给 W5 做创建入口联验。各 worker 在原工作树做离线验证和本地提交，真实集群、宿主机及用户数据由统筹在联合窗口验收。缓存优先，复用现有镜像。registry 落 NAS 与远程入口另列后续工作。

## W1 · 采集器重启恢复

沿用 `/home/jay1an/coder/worktrees/w1-platform-storage`。以中央 `a653035` 的 `deploy/lab-resources/podresources-acl/`、`gpu-collector.yaml` 和 R36 现场报告为准；中央已包含 ACL 命令行入口修正。

提交 kubelet 重建 socket 或节点重启后的访问恢复方案。限定两台 T4、固定 GID 63001、原目录与 socket、有效 ACL 及特定 collector。保持采集器非 root、PVC 只读和现有命名空间准入范围。验证实际 CLI、正常重复执行、重建 socket 后恢复、撤销和失败回退。若采用 systemd，检查触发有界，覆盖 socket 长期存在时不会循环执行。隔离验证尽量复用本机真实 ACL 工具和临时 Unix socket；宿主机实际重启留到联合窗口。

交付提交号、可审的宿主机安装/撤销步骤及 `docs/reports/W1-R37.md`。无 root 和真实节点写入，无需等待 W2/W3。

## W2 · T4 池与审批配置

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`。以中央 `a653035` 为准，复用 `services/lab-policy/scripts/gpu-pilot-r33/`、Policy 现有 `gpu-standard`、`tesla-t4-16gb` 和预算/Grant。向 W3 先交池、已登记型号、模板 UUID/版本映射及申请规格接口。

准备受控启用配置。测试成员未批准或超额被拒绝，获批一张 T4 时可启动，完成停止后额度按实际回收恢复。验证另一成员无 Grant 无法启动，以及 CPU 仍可按额度直接创建。优先复用现有 handler/数据库测试和上线接线，产物仅用合成身份及输入样例。使用实际活动模板版本、用户 UUID 和额度的时机留给联合窗口。

交付可复验的启用/停用步骤、提交号和 `docs/reports/W2-R37.md`。不修改真实账户、额度、数据库或节点。

## W3 · T4 专用模板

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint`。以中央 `a653035` 的 `deploy/coder-pilot/workspace/` 为准，参考 R35H 实测 archive 与 `deploy/coder-pilot/workspace/profiles/gpu-t4-r33.tfvars`，后者含旧镜像占位配置，现场镜像引用用 R35H 报告中已实测的 `lab.local/gpu-dev`。

准备 `lab-gpu-t4` 独立模板发布包，首批每工作区一张 T4，兼容 `lab-nvidia-workspace` 与两台计算节点。保留 Web Terminal、SSH、VS Code、JupyterLab、现有 Longhorn 个人盘和只读 `/datasets`、`/models` 接法。在现有 helper、运行准入和额度路径上校验 GPU 型号、整卡数和身份。模板与镜像版本治理沿用现有规则。测试目标 Terraform、无 Grant/错型号的拒绝及 CPU 分支回归，继续使用测试身份 fixture。最终池与模板映射等 W2 的接口产物；W1 的恢复包仅在联合发布时汇合。

交付源码/模板 profile、提交号、最小测试与 `docs/reports/W3-R37.md`。无镜像下载、现场发布、真实用户/工作区改动。

## W5 · 合流后联验

等统筹指定的中央合流提交。用实际模板与 Policy 配置跑一条已批准 T4 启动到停止回收路径，加未批准、超额及 CPU 路径的对照。W1 交付后另复查真实 CLI 回归与 socket 重建证据。交付 `docs/reports/W5-R37.md`，将隔离结果与现场待验证项分别记清。统筹和用户验收真实 GPU、首页可见模板及连接体验后再决定首批开放范围。

## 第一轮复验 · W2 和 W3 可以同时修订

- W2 从 `6697727` 继续。`TestR37T4PilotApprovalAndRelease` 已复跑通过。把实际 `--mode enable` 的 SQL 应用到已有关闭池时，结果仅打开了池，原租期 1 秒和空审批等级仍在。现有 `store.EnsurePool` 已有覆盖策略字段的语义。修复启用的 insert 与 update 行为一致，并拒绝全零模板 UUID 与版本 UUID。复跑前先用修订工具将 `target/review-r37-coordinator/trial-config.json` 生成新的 `enable.sql`，再在隔离 PG 运行 `TestReviewR37ReenableRestoresApprovalPolicy`。补测有旧策略的已有池与空库两条路径。证据 `target/review-r37-coordinator/policy.log`，回归源文件 `pool_seed_test.go` 和 `store-overlay.json` 同目录。
- W3 从 `3f9a3a2` 继续。Terraform 3/3 及节点标签脚本通过。`build_package.py` 默认输出到 `dist/`，如果 `dist/` 有前次归档，新包会带入旧包。将 `dist` 排除并在临时目录验证连续出包，旧归档应排除、`main.tf` 和依赖脚本应保留。现场上传用现有 Coder 导入路径消费解压后的 tar，不改当前 CPU 模板。

两份修订可并行，W5 等合流后的入口验收。W1 的采集恢复另行推进，T4 模板和审批配置的离线验收可先完成。

## R37B · 创建入口联验交接

W2 `5445c97` 与 W3 `dba9049` 的修订已合流。统筹用真实渲染 SQL 在隔离 PostgreSQL 复测旧池重开、新配置审批和租期，两个全零 UUID 均拒绝。Terraform 三项以及连续打包均通过。打包回归改用临时工作目录，已有 `dist` 不受测试影响。

W5 使用统筹发出的合流提交及 `target/review-r37-coordinator/lab-gpu-t4.tar.gz`。先核对实际包内 profile 的 `tesla-t4-16gb`、1 张卡、`lab-nvidia-workspace` 与 Policy `gpu-standard` 的登记输入一致，再用真实生成的 seed 和隔离服务验证申请审批、启动到停止回收。可与 Terraform 消费端证据衔接，逐项注明覆盖层。对照未批成员、错误型号或超额、原 CPU 入口。提交源码版本、命令和结果至 `docs/reports/W5-R37.md`。真实模板登记、节点标签和实卡仍由统筹在联合窗口执行。
