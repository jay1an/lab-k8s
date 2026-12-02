# 原 W5 R32H：工作区监控与真实模板入口短验

**现在可以开始，W1/W3 已交付并合流，无并行依赖。** 沿用原 W5 会话/目录，不新建 worker/代理/分支/worktree，不自动联系其它会话。

## 固定输入和范围

- 中央 `/home/jay1an/coder/development`，分支 `integration/review-round6-closeout`。
- 完整冻结 ref **c9ec61c0f66514e2df8332e43285c04285b06d14**；之后仅统筹文档/QA，当前监控产品保持此输入。
- 读 `docs/reports/COORDINATOR-R32G-ACCEPTED.md`、W1/W3 的 R32G 报告。工具在 `deploy/workspace-observability-r31/`，模板和入口在 `deploy/coder-pilot/workspace/`。
- 不 checkout/reset 中央、不修产品；只写自己的 QA/报告并明确提交自己的文件，保留他人改动。无 root、真实账号/Secret/库/集群/NAS/用户 Pod、profile/Home、镜像构建/导入/下载或网络变更，不推远端。
- 不重跑 R31/以前的存储/身份/准入/配额/Portal 矩阵或全 SHA；Tailscale 是独立方案，本轮没有实现，不把它列为监控交付缺陷。

## 最短复现

```bash
cd /home/jay1an/coder/development
python3 scripts/review/r32-monitor-review.py \
  --w1 /home/jay1an/coder/development \
  --w3 /home/jay1an/coder/development \
  --out target/w5-r32h/central-review.json
```

统筹中央 10/10 已过，包含受控真实 CPU 子进程、最终两卡屏幕行、40x4 真 PTY、GPU 错误/未知语义、watch、多行文本依赖、真实 Terraform 表达式安装/profile、镜像 PATH 重设。只在自有临时目录运行。

## 独立确认，短而实际

1. **真实安装入口，而非另一份手工 wrapper。** 从模板实际 script 表达式经 Terraform 渲染，在自有临时目录执行（仅重定向硬编码工具安装路径，HOME 也为临时目录）；用生成的 `workspace-status` 测 login/nonlogin 可发现、非 TTY 默认/metadata 显式 JSON、text 多行、PTY 默认 TUI 和 q/Ctrl-C 退出恢复。不要只判断 chmod 或 grep 文件名，也不写真实 `/tmp/coder-bin`/用户配置。
2. **CPU/内存为本工作区口径。** 核心限制来自 cgroup，进程增量用真实 elapsed/CPU 额度、内存 RSS 不等同整个含缓存 cgroup；缺失上限不能假 0 或无限。复用原 6 个 monitor 目标即可，不再做主机压测。
3. **GPU 显示与布局。** 合成 0/1/2 卡及 mismatch/不可用/未知数值；两卡不被表头覆盖，未知不假 0、不显示可能属于节点其它卡的详情；小屏/缩放不崩溃。假卡不当成真实 T4 通过，不读取真实用户进程或进入已有工作区。
4. **兼容与交接。** JSON 保原 workspace_runtime_v1 语义，无 ANSI/进程表/键盘等待；watch 能持续退出。canonical 与模板实际安装全部文件一致；现有 profile 内容/用户 PATH 保留、幂等/并发。关注当前变化，不重测无关服务。

有明确阻断就给最短复现，表面文案建议与功能阻断分别说明，不扩大本轮任务或自行修复源码。没有阻断可判本源码候选通过。

## 交付

`docs/reports/W5-R32H.md`，必要 QA 仅 `scripts/review/w5-r32h-*`。列冻结 ref、真实命令、通过/失败/skip、清理结果及现场未验边界；skip 不计通过。只提交自己的文件。

本轮尚未部署新模板、启停用户工作区或验证真实 GPU；后续由统筹和用户择时现场验收，不由你读取真实凭据或操作集群。
