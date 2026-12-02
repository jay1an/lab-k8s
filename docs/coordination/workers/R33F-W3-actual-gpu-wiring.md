# 原 W3 R33F：正确的 GPU 配置与实际 W2 接线

沿用原 W3 会话/工作树/分支，起点 680a228/4a6c03e，不新 worker/代理/自动消息。读中央 `docs/reports/COORDINATOR-R33-REVIEW.md`。W2 已合至中央 501b87f 并通过随机 PG 定向复测；其输入说明随后由统筹澄清预算/响应层次，读取中央最新 `services/lab-policy/scripts/gpu-pilot-r33/`，不再等 W2 新开发。

**可与原 W1 同时开始。** 先修下面配置/真实消费者，最终镜像引用等 W1 R33F 可用成品；不要填旧的不完整13G候选。

## 必修

1. 有 image_catalog 时 Jupyter 取 `environment_jupyterlab[environment]`。当前 profile 未提供映射，实际求值 false；按 W1 最终能力为 GPU 环境配置正确映射，真正生成 app/startup，不能只改 legacy enable_jupyterlab。
2. 当前 `public_volume_claims={}`，实际试点无公共挂载。交可执行输入渲染，把可信批准 owner→models/datasets 写入最终 tfvars；示例可用显式合成 owner，真实由统筹回填。保仅该 owner 的只读 claims，不能用全局启用、任意 NFS 路径或普通成员提交决定授权。补最终模板 volumes/mounts 断言，Home 保持、Scratch/旧独立 SSD 关闭。
3. 默认 profile 校验器路径应指向实际 profile；校验要覆盖**最终配置**的 Jupyter/public claims/环境能力，不是仅按固定空格匹配几个字符串。不要允许占位版本一路被宣称可上线。
4. **消费 W2 真实输出，而非只读 fixture 后手填 Constraints。** 复用中央回环 PG/Go overlay模式，实际 Policy handler/既有 helper进程输出给模板，以及实际 `/internal/v1/admission/decide` JSON 经 HTTPProvider/StrictProvider 到完整 Handler.Review。Admit 的顶层 gpu 与 Decide 的扁平 constraints.gpu_* 需分别接对；Home/owner/build/reservation/UID等完整可信字段不能在消费者侧猜造。保一个正例和错 count/model/owner 拒绝，不需要重跑全旧矩阵。
5. W1 成品到位后，环境ID/镜像引用/工具路径与最终 profile 对齐；独立 GPU 模板登记顺序和最小联合步骤可由统筹正常接口回填真实 UUID/批准。试验1CPU/2Gi只是工作区规格，不能把 r22a 原有 CPU/RAM/Home/workspace预算降到此值，仅拟新增单GPU额度。

中央 `scripts/review/r33-profile-review.py --source <本树> [--profile <最终渲染tfvars> --owner <对应UUID>]` 已用真实变量定义和 Terraform console 复现 jupyter=false/claims=[]，当前0过2失败；可使用你生成的最终输入来验，不修改判据。

不改当前CPU模板68050/active9d，不动用户Pod/个人盘/真实库/Secret/额度/集群/NAS/网关，不root/导入/下载/发布/Tailscale，不代改W1/W2。现有 r22b 不作为清理目标。只本轮短测试，无旧矩阵/SHA。

本地提交与 `docs/reports/W3-R33F.md` 列消费W1/W2 refs、最终输入渲染与实际跨进程/HTTP结果、未验现场。候选组合就绪后统筹合流再给原W5短验，不 push。
