# R32F 复核：原八项关闭，监控布局两项待原 W1 收尾

2026-12-02，新加坡时间。

## 已通过

- W1 `2b348f1`；W3 产品 `3cdf125`、报告 `5caea28`。
- 统筹复跑此前八个目标，**8 passed / 0 failed**：真实短时进程 CPU 增长 32 ticks 后显示约 49%；mismatch 不展示卡详情；采集失败不再显示未分配；GPU 利用率可见；未知上限语义、watch 多帧、真实 Terraform 生成脚本安装 0755 与 profile、登录镜像工具 PATH 都通过。
- W1 原 5 个 monitor 测试、W3 profile 测试/startup checker 通过。两文件 canonical 与模板副本逐字相同。
- 这是临时文件/宿主 PTY 验证，不是已在用户当前 Pod 或真实 GPU 上通过。

## 新增两项真实展示反例

| 用例 | 实测 | 原因 |
| --- | --- | --- |
| 两张已分配 GPU | 最终屏幕只保留第一张 | 第二张画在 row 4，紧接着固定 row 4 的进程表头将其覆盖；更多卡还会覆盖进程行 |
| 40 列、4 行真实 PTY | exit 1，`_curses.error: addnwstr() returned ERR` | 固定访问 row 4/5，无终端高度检查 |

`scripts/review/r32-monitor-review.py` 已追加这两项，使用最终屏幕行检查与真正自有 PTY，全部为合成输入。最新证据 `target/review-r32g-monitor/review.json`：**8 passed / 2 failed**。不是把原通过结果改判为失败。W1 报告中的“全部分配卡/缩放安全”仍未达到实际行为。

## 下一步及边界

1. **先发原 W1 R32G**，只改同一布局问题：按 GPU 区实际高度安排进程表；小窗口安全裁切或提示，退出和 resize 可用。
2. W1 提交后，**再发原 W3 R32G**，仅同步成品并运行真实生成脚本的安装/PTY 短测。W3 此前的 heredoc/PATH 修复已接收，不返工。
3. 统筹短复核、合流后才给原 W5 验本轮，不先验旧半成品。W2/W4 本轮无任务，不新增 worker、不重跑历史矩阵或 SHA。

本轮未合入/发布新产品、未更新模板或修改真实用户 profile、Home、Pod、库、NAS、网关，现网保护口径沿上一轮。小轮只本地提交。

## 新接入方向

用户提出只公开 Web 入口，工作区自动启动 Tailscale。此方向可行，独立方案见 `docs/coordination/R33-WEB-TAILSCALE-PLAN.md`。统一 tailnet 或各自 tailnet 尚在等待用户选择；该选择不阻碍本轮监控修订。未安装 Tailscale、下载镜像、申请 auth key 或开放公网。
