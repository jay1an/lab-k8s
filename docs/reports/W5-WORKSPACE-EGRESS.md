# W5 工作区公网出站第一轮独立验收

2026-12-10，新加坡时间。固定候选 **`8621313`**（中央 `794d5be`），W1 `2771555`、W3
`f7834de` 已合入。验收在 `/home/jay1an/coder/development` 与 `lab-control-01` 只读
Kubernetes 上下文执行；未应用 NetworkPolicy、未启停用户工作区、未采集凭据。

## 1. W1 探针

```bash
cd /home/jay1an/coder/development
python3 deploy/workspace-egress/test_egress_probe.py
# Ran 5 tests — OK
```

覆盖：

- `classify_http`：401 → `http_reached_auth_required`，403 → `http_reached_forbidden`，
  200/302/404/5xx 分别分类；
- 下载、Git 浅克隆、pip 依赖三项纳入 `required_ok`，任一失败 CLI 返回非零；
- 代理环境、`PIP_CONFIG_FILE`、Git system/credential/hook 被隔离，输出清理虚拟凭据；
- `--no-network` 独立检查仍返回 0；临时目录清理。

现场基线（`target/review-workspace-egress/baseline-direct.json`，实际执行 exit **1**）：

| 项 | 结果 |
| --- | --- |
| DNS github/npm | ok |
| curl `https://example.com/` | error，0 bytes，timeout |
| Git ls-remote / shallow clone | timeout |
| pip `six==1.16.0` | error（`No module named pip`） |
| 三个 Agent 匿名端点 | connect_error |
| `summary.required_ok` | **false** |

这证明“DNS 可解析但必要 HTTPS/Git/依赖未通过”时探针不会误报成功；未在 W5 重新执行真实
公网调用，也未做模型账号任务。

## 2. W3 单工作区规则

```bash
cd /home/jay1an/coder/development
python3 deploy/candidate-artifacts/workspace-egress-pilot/test_render_egress.py
# egress render OK: exact workspace selector, HTTPS 443, public-only excludes,
# invalid inputs rejected

kubectl apply --dry-run=server -f deploy/candidate-artifacts/workspace-egress-pilot/candidate.json
# networkpolicy... created (server dry run)
kubectl get networkpolicy lab-egress-pilot-bed3deb4 -n coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62
# NotFound（dry-run 未创建对象）
```

实际只读核对：

- namespace `coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62` 中，
  `lab.example/workspace-id=bed3deb4-e618-4b2b-86f4-5e4022e4d9aa` 的 Pod 只有
  `blush-mollusk-13` 一个；其实际标签与候选 selector 四项完全匹配：
  `app=coder-workspace`、`lab.example/managed-by=lab-runtime`、
  `workspace-id=bed3deb4…`、`owner-id=0a985f29…`。
- 候选对象名 `lab-egress-pilot-bed3deb4`，仅 Egress，TCP/IPv4 443；无 Ingress；
  排除私网/Pod/Service/Tailscale/link-local/metadata/管理网段。
- metadata 不带 Runtime `managed-by=lab-runtime`，Runtime 不会把它当受管对象清理；
  撤除按同一文件或对象名删除，仅删本轮对象。
- 服务端试算返回 created (server dry run)，随后 `get` 为 NotFound，确认没有创建。
- 其他工作区/owner/基础设施不满足四项 selector；空/非 UUID/namespace 不匹配/
  越界 exclude 均被 renderer 拒绝。

## 3. 现场边界

- 未实际 apply 策略，故 **未验证** Calico/NAT/上游防火墙是否放行公网 443；未验证
  IPv6、DNS/HTTPS 真通，也未验证模型 API 业务调用。
- 未在 GPU 工作区/另一计算节点复跑；未验证既有登录、Home、同账号互通在策略应用后的
  实际连通；这些由统筹现场应用后执行。
- 未执行真实 Git 浅克隆/依赖下载；W1 基线只证明当前失败会返回非零。

## 结论

固定 `8621313` 的探针失败语义、401/403 分类、代理/Git/pip 隔离，以及 W3 规则的单工作区
精确 selector、HTTPS 443、私网排除、无效输入拒绝、按名称撤除和服务端 dry-run“不创建”
均通过隔离验收。现场 NetworkPolicy 应用、公网实际下载/Git/依赖/Agent 业务和 GPU/第二节点
仍待统筹联合窗口；当前不能宣称公网出站已开通。

## 统筹复核 · 依赖下载入口

现有 CPU 工作区默认 `python3` 来自 Jupyter 环境，缺少 pip 模块。系统已安装 `/usr/bin/pip`，可使用系统 Python。统筹在 `80b35a0` 让探针优先使用已有 `pip` 命令，并保留模块方式作为备用。六个单测通过。同一工作区在规则尚未应用时复跑，确实发起了 PyPI 连接并超时，探针返回 1。独立 `curl` 到同一 PyPI 来源也连接超时。新版证据为 `target/review-workspace-egress/baseline-with-pip.json`。本修正限验收探针，W5 核对的规则未变。
