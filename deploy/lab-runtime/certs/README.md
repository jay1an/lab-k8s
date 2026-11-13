# lab-runtime 部署与证书流程

本目录所有清单都由 W3 编写并只在本地渲染/校验。**实际 `kubectl apply` 属于集群管理写操作，按
`docs/coordination/PRIVILEGED-OPERATIONS.md` 留到与用户联合验收时由统筹执行。**

## 文件

| 文件 | 作用 |
| --- | --- |
| `namespace.yaml` | `lab-runtime-system`，Restricted PSA |
| `serviceaccount.yaml` | 控制器/webhook 身份 |
| `rbac.yaml` | `lab-runtime` 控制器 ClusterRole；`lab-runtime-provisioner`（供每用户 Namespace 绑定） |
| `deployment.yaml` | 2 副本，非 root、只读根、seccomp RuntimeDefault、PDB 保护 |
| `service.yaml` | Service 443 → 9443，PodDisruptionBudget `minAvailable: 1` |
| `webhook.yaml` | 三条 `ValidatingWebhookConfiguration`（workload / binding / ephemeralcontainers），`failurePolicy: Fail`，只匹配 `lab.example/managed-by=lab-runtime` 的 Namespace |
| `policies/static-rules.yaml` | 原生 VAP：nodeName、hostNetwork/PID/IPC、hostPath、hostPort、privileged、计算节点选择、replicas≤1 |
| `networkpolicy.yaml` | 仅放通 API Server、DNS、策略后端；CIDR 与端口为占位值 |
| `certs/` | 本地生成 CA/服务端证书并注入 `caBundle`，不接触集群 |

## 本地渲染（无提权、无集群写）

```sh
kubectl kustomize deploy/lab-runtime > /tmp/lab-runtime.yaml
deploy/lab-runtime/certs/gen.sh /tmp/lab-runtime-certs
deploy/lab-runtime/certs/render.sh /tmp/lab-runtime-certs > /tmp/lab-runtime-webhook.yaml
```

## 待联合验收：安装步骤（需集群管理权限）

前置只读检查：

```sh
kubectl get ns lab-runtime-system            # 期望 NotFound
kubectl get validatingwebhookconfiguration lab-runtime-workspace   # 期望 NotFound
kubectl get validatingadmissionpolicy lab-runtime-static-pod       # 期望 NotFound
kubectl auth can-i create namespaces --as=system:serviceaccount:lab-runtime-system:lab-runtime
```

执行（示例）：

```sh
kubectl create namespace lab-runtime-system --dry-run=server
kubectl apply -f /tmp/lab-runtime.yaml
kubectl -n lab-runtime-system create secret tls lab-runtime-webhook-tls \
  --cert=/tmp/lab-runtime-certs/tls.crt --key=/tmp/lab-runtime-certs/tls.key
kubectl apply -f /tmp/lab-runtime-webhook.yaml
kubectl -n lab-runtime-system rollout status deploy/lab-runtime
```

成功判据：两个副本 Ready；`/readyz` 通过；在隔离测试 Namespace 中，未授权 Pod 被
`SECURITY_RULE` 拒绝；系统 Namespace 的工作负载不受影响。

回滚：删除三条 webhook 配置 → 删除 VAP binding/policy → 删除 Deployment/Service。
删除 `lab-runtime-system` 前确认其中没有需要保留的对象；该 Namespace 不含用户数据。

**注意**：`failurePolicy: Fail` 生效后，webhook 不可用会阻止受管 Namespace 的新建工作负载。
上线前必须确认 `/readyz`、副本数与 PDB 全部正常；回滚时先删除 webhook 配置，再处理 Deployment。
