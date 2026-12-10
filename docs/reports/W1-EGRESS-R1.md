# W1：工作区出网探针补修

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`，从 `441af7c` 继续
- 仅改 `deploy/workspace-egress/` 与报告；无真实工作区/集群操作

## 修复

1. **三项现场验收纳入汇总/退出码**
   - `summary.download`、`summary.git_clone`、`summary.dependency`
   - 任一非 `ok` → 进程 exit 1；各项仍保留独立诊断
   - `summary.dns_ok/tls_ok` 和 `agent_http` 分类独立；401=`需要认证`，403=`已到达被拒绝`，
     都不影响模型任务结论的单独记录
2. **移除对照代理模式**
   - 探针只做真实直连；清除所有代理变量、curl `--noproxy '*'`、Git 空代理
   - 不再存在 `--use-env-proxy` 与“Python 直连但 curl 走代理”的矛盾；证明用本地命令参数
     回放即可
3. **Git/pip 隔离**
   - 临时 `HOME`、`GIT_CONFIG_NOSYSTEM=1`、临时 `GIT_CONFIG_GLOBAL`、`GIT_TERMINAL_PROMPT=0`、
     `GIT_ASKPASS=/bin/false`、`core.hooksPath` 不使用用户配置
   - pip `PIP_CONFIG_FILE=/dev/null`、临时 `PIP_CACHE_DIR`、`--no-cache-dir`、
     `--index-url https://pypi.org/simple`，禁用交互
   - 命令输出脱敏 URL userinfo 和 token/password/secret/authorization；合成含凭据配置测试
     不显示其值

## 测试命令

```sh
cd deploy/workspace-egress
python3 -m unittest test_egress_probe -v
python3 egress-probe.py --no-network --timeout 2
```

```text
--- PASS: test_classify_http
--- PASS: test_proxy_env_is_sanitized_and_cleared
--- PASS: test_required_three_checks_and_sanitize
--- PASS: test_no_network_document_and_cleanup
Ran 4 tests ... OK
```

## 对照证据（本地命令回放，不访问外网）

1. 直连：`clean_env()` 移除全部代理变量，curl 参数含 `--noproxy '*'`，Git 无代理配置；
   代码/测试断言 `NO_PROXY=*`。
2. 三项失败退出：`required_ok` 对下载/克隆/依赖任一 error 返回 False；CLI 据此 exit 1。
3. 隔离/脱敏：`isolated_env` 的 HOME/PIP_CONFIG_FILE/GIT_CONFIG_* 指向临时目录；
   `sanitize("https://user:secret@...")` 不输出 secret，测试通过。

## 未执行

未在真实 CPU 工作区运行 DNS/TLS/下载/克隆/依赖/Agent 调用；现场由统筹执行。
