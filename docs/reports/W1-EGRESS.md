# W1：工作区公网出站最小验收工具

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`，提交基线 `7879699`
- 新增 `deploy/workspace-egress/egress-probe.py`、测试、README
- 无集群/账号/NAS/工作区操作；只做本地 `--no-network` 与单元测试

## 1. 探针内容

`egress-probe.py`：

- 默认 **direct**：清除所有 `*_proxy` 变体，curl `--noproxy '*'`，不继承个人代理；
  `--use-env-proxy` 显式切换并标记 `mode=inherited-proxy`
- DNS（IPv4）、TCP/TLS（证书 subject）、HTTP 状态、`curl` 小文件、GitHub 浅克隆、
  `git ls-remote`、PyPI `six==1.16.0` 下载、工具版本
- 每次使用新 `mktemp` 目录，`finally` 清理；不写 Home，不读/打印凭据
- 分类：`dns_error`、`connect_timeout`、`tls_error`、`connect_error`、
  `http_reached_ok`、`http_reached_auth_required`（401/403）、4xx/5xx
- 匿名模型端点只测可达性；Codex/Claude/dsh 实际任务需授权测试账号，单独记录

## 2. 运行命令

```sh
python3 deploy/workspace-egress/egress-probe.py --timeout 8 --output /tmp/egress.json
# host comparison only, explicitly labelled:
python3 deploy/workspace-egress/egress-probe.py --use-env-proxy --timeout 8
# schema/tool check without network:
python3 deploy/workspace-egress/egress-probe.py --no-network
```

## 3. 本地测试

```text
cd deploy/workspace-egress
python3 -m unittest test_egress_probe -v
--- PASS: test_classify_http
--- PASS: test_proxy_env_is_sanitized_and_cleared
--- PASS: test_no_network_document_and_cleanup
Ran 3 tests ... OK
```

测试覆盖 HTTP 分类、代理变量清理/脱敏、无网络文档与临时目录清理。未在真实 CPU 工作区
执行 DNS/TLS/克隆/Agent 调用；现场结果由统筹/用户按批准范围运行。

## 4. 复用

同一脚本可在 GPU 工作区和另一计算节点运行；只改运行位置，不新增镜像/下载。
