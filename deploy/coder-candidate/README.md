# 官方 Coder v2.38.7 隔离候选（W3）

这是**旁路候选**的定义，不是切流，也不是可部署结果。所有输入齐全并通过 `render.sh` 之前，
入口会拒绝渲染；脚本没有 `--apply`，也不会连接集群。

## 1. 现场只读盘点（2026-11-14）

| 项 | 实际值 | 对候选的影响 |
| --- | --- | --- |
| Ingress | 无（`kubectl get ingress -A` 为空，也无 IngressClass） | 不能假设写一个 Ingress 就能对外；发布方式必须由 operator 明确 |
| 现有 Coder | `lab-coder-pilot/coder` 为 **ClusterIP 18443**，另有一个 `coder-preview-dns` NodePort 30053 | 候选不复用，也不改它 |
| 控制节点 :443 | 有进程监听 `10.0.0.179:443`，进程属主不可读（无 root） | **未识别**；候选不接这个入口，需现场确认它是什么再决定复用与否 |
| DNS | 本机 `getent hosts coder.lab.internal` **未解析**（客户端用自己的 DNS/hosts） | 候选域名必须在现场 DNS 显式添加 |
| 证书 | 无 cert-manager | TLS 证书由现场 CA 签发后以 Secret 提供 |
| 命名 | `lab-coder-official`、`lab-policy`、`lab-runtime-system`、`lab-platform` 均**不存在** | 无冲突；`lab-portal`、`lab-ssh`、`lab-storage-system` 已占用，不触碰 |

## 2. 候选参数（与 W2/W4 必须一致）

| 参数 | 候选值 | 说明 |
| --- | --- | --- |
| 主站 origin | `https://coder-candidate.lab.internal` | 独立于现网 `coder.lab.internal` |
| 应用 wildcard | `https://*.apps.coder-candidate.lab.internal` | 与主站分离，不能挂在 `*.coder-candidate…` 下 |
| 服务端口 | 容器/Service 3000 | 对外 443 由现场发布层终止 |
| 对外端口 | 443（建议） | 若走 NodePort，另行指定并记录 |
| Cookie | 官方 `coder_session_token` | 由官方实现处理；入口层必须保留 Cookie 与 `Set-Cookie` |
| WebSocket | 需在发布层允许 Upgrade | 终端与 IDE 依赖它 |
| 回跳 | 官方 `CODER_ACCESS_URL` 与 wildcard 必须完全一致 | 否则登录/应用预览会跳错域 |

> 发布层是本次**唯一未定**的现场输入：由于没有 Ingress controller，且控制节点 443 的属主未知，
> 候选不预设“写 Ingress 即可”。联合验收时先识别现有 :443 发布方式（host 反向代理/端口转发），
> 再决定是新增同机制的一条路由，还是给候选一个独立 NodePort。
> 无论哪种，都不新增通配网络放行，也不改现网 DNS/证书。

## 3. 候选包含什么

| 对象 | 作用 |
| --- | --- |
| Namespace `lab-coder-official` | Restricted PSA；不复用旧命名空间 |
| ServiceAccount `coder` | Provisioner 身份；各用户 Namespace 的 RoleBinding 由 W3 控制器创建 |
| ConfigMap `coder-env` | AccessURL、wildcard、helper 绝对路径、离线 terraformrc |
| Deployment `coder` | **官方镜像（digest 固定）**；Terraform/provider/helper 从 W1 的运行时包 PVC 只读挂载 |
| Service `coder` | ClusterIP 3000 |
| NetworkPolicy | 入站仅 3000；出站仅 DNS、候选 PG、Policy 内部 8100、API 6443 |

不含：Ingress、证书签发、PVC/PV、Secret 值、镜像导入、任何集群写。

## 4. 输入

见 `inputs.example.env`。`render.sh` 会拒绝：缺失值、`REPLACE`/`fake`/`example.invalid`/`:latest`、
非 digest 镜像、非 https 或带路径/参数的 AccessURL、非 `https://*.` 的 wildcard。

```sh
cp inputs.example.env /secure/candidate.env   # 填好后再渲染
sh render.sh --check-inputs --inputs /secure/candidate.env
sh render.sh --inputs /secure/candidate.env --out /tmp/candidate.yaml
```

`/tmp/candidate.yaml` 只用于审阅；**本轮不 apply**。

## 5. 联合验收操作顺序（operator 执行，全部待批）

前置检查：

1. `kubectl get ns lab-coder-official` → 期望 NotFound；若存在则停止，先确认是谁创建的。
2. `kubectl get pvc -n <RUNTIME_PACK 所在命名空间> <RUNTIME_PACK_CLAIM>` → Bound。
3. 运行时包内 `bin/terraform`、`bin/lab-policy-helper` 可执行，`SHA256SUMS` 校验通过。
4. 候选 PG 已由 W1 独立持久化并可连接；**未恢复旧库前不得启动旧用户工作区**。
5. Policy 内部监听 8100 可达（NetworkPolicy 已放通），provisioner token 已在 Secret 中。
6. TLS 证书已由现场 CA 签发，Secret 名称与发布层配置一致。

部署：

```sh
kubectl apply -f /tmp/candidate.yaml
kubectl -n lab-coder-official rollout status deploy/coder --timeout=180s
kubectl -n lab-coder-official get pod,svc
```

成功证据：Pod Ready；`/healthz` 通过；Coder 日志无 `dial tcp` 到旧库；`coder` 能读到运行时包内
terraform 版本（日志或 `kubectl exec -- coder version`）。

停止条件（任一命中即停并回滚）：命名空间已存在、PVC 未 Bound、运行时包校验失败、PG 不可达、
证书/域名未就绪、发现与现网 Coder 同名资源冲突。

## 6. 候选验收清单（模拟与现场分开）

| # | 场景 | 预期证据 | 停止条件 |
| --- | --- | --- | --- |
| 1 | 新合成账号 + 持久 Home | 账号 UUID 与 Home Ready 在 Policy/DB 可见 | Home 非 Ready 仍尝试启动 → 停 |
| 2 | CPU 工作区启动 | Pod Running，账本占用 | Pending 超过阈值 → 停 |
| 3 | 未授权 GPU 拒绝 | 准入 `ACCESS_DENIED`/`APPROVAL_REQUIRED` | 放行 → 停 |
| 4 | 批准整卡后启动 | 1 张 T4 被分配，账本 COMMITTED | 多卡/换池 → 停 |
| 5 | 停止 → 确认释放 | Pod 消失 + `released=true` 后账本释放 | released=false 仍释放 → 停 |
| 6 | 重启 | Home 数据保留，新 build 新 reservation | 旧 UID 复用 → 停 |
| 7 | 跨用户/卷/网络 | 404/拒绝；跨账号 TCP 不通 | 任一越权 → 停 |
| 8 | 网页终端 | 输入/缩放/断线重连 | 依赖模拟 → 记为未执行 |
| 9 | JupyterLab | 保存、内核 WebSocket、重启读回 | 同上 |
| 10 | 浏览器 VS Code | 打开 Home/终端 | 同上 |
| 11 | 桌面 VS Code | 官方页交接可用，用户点“前往 Coder 连接” | 声称一键连上 → 停 |
| 12 | SSH / 端口预览 | `coder ssh` 可连；预览仅 owner | 端口暴露给他人 → 停 |

第 8–12 项必须有真实 Coder/集群，本轮**未执行**；`coderaccess` 的本机 HTTP 测试只证明 JSON 结构，
不证明 PTY/IDE/SSH/代理链路。

## 7. 回滚

- 只删除候选自身对象：`kubectl delete -f /tmp/candidate.yaml`（会删 Deployment/Service/NetworkPolicy/ConfigMap/SA/Namespace）。
- **不删除**：任何 PVC/PV、Home 目录、数据库、Policy 账本、准入 webhook。
- 若 Namespace 内有需要保留的 PVC，先 `kubectl get pvc -n lab-coder-official` 并记录，**不要**直接删 Namespace；
  改为删除工作负载对象并保留 Namespace。
- 回滚不关闭 gate、不放开网络、不重启旧 `lab-coder-pilot` Pod（旧库仍是 emptyDir）。
