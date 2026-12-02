# R32G：监控源码已通过并合流，交原 W5 短验

2026-12-02，新加坡时间。

## 结论与固定输入

原 W1 `f028230`、原 W3 产品 `61200f5`/报告 `95aaab7` 已复核，通过此前全部 10 个目标。依赖的 R32/R32F 提交一并合入中央，完整冻结 ref：

`c9ec61c0f66514e2df8332e43285c04285b06d14`

中央分支 `integration/review-round6-closeout`，目录 `/home/jay1an/coder/development`。此 ref 之后本轮只新增统筹文档/QA，产品不改。两原 worker 均无新任务；现在只给原 W5 本轮短验，不新开 worker 或自动联系其它会话。

## 统筹实际验证

- worker 组合及中央完整合流各跑一次 `scripts/review/r32-monitor-review.py`，均 **10 passed / 0 failed**。中央证据 `target/review-r32g-integrated/review.json`。
- 连续进程 CPU 短时子进程增加 33 ticks，第二帧约 50.6%，不再恒 0；两张 GPU 在最终屏幕均可见；40x4 真正 PTY 退出 0、无异常。
- GPU mismatch/不可用、TUI 利用率、未知上限、watch 多帧、真实 Terraform 渲染后安装 0755/profile、镜像登录 PATH 目标都通过。
- 中央原 monitor 的 6 个测试、profile 测试与 startup checker 通过。
- 中央 `terraform fmt -check`、`terraform validate` 通过；validate 使用原 W3 已有离线 `.terraform` provider 缓存，无 init/联网下载。
- 中央 canonical 与模板安装副本的 monitor/status 两文件逐字一致。

没有重跑历史全矩阵或 SHA 审计。上述 GPU 为合成数据、PTY 为宿主自有终端，不声明真实 GPU/用户 Pod 已验证。

## 下一步与现场边界

原 W5 提示词 `docs/coordination/workers/R32H-W5-terminal-monitor.md` 可现在发送，输入已完整，无须等待 W1/W3。仅验当前监控/真实安装入口和几项相关边界，保留原测试判据，不修改产品。

W5 通过后统筹准备新模板版本及现场验证；当前尚未上传/激活新模板、更新镜像或重启任何工作区。本轮没有进入/改写用户 profile/Home、真实账号/Secret/库、集群/NAS/网关。当前用户继续使用原版本，不会因源码合流自动得到新命令。小轮只本地提交，未再次推 GitHub。

## 接入方向修正

用户最新确认：本地继续 Coder 原生连接；Tailscale 仅补充校外远程连接，不能成为资源申请/工作区启动/本地使用的前置依赖。已更新 `docs/coordination/R33-WEB-TAILSCALE-PLAN.md`。远程接入可按工作区开通，开通后随启动自动连接；入口并存，不按访问源 IP 自动改路由。tailnet 管理归属仍待选择，未安装或改网。
