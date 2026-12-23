> 历史文档，仅用于追溯早期实现。开发前请先读[当前说明](README.md)。

# lab-runtime

每用户 Namespace、配额投影与工作区准入的执行组件。只依赖 Go 标准库（现场无外网、无模块缓存），
可离线构建与测试。

## 职责

| 角色 | 说明 |
| --- | --- |
| `controller` | 从 W2 的期望状态快照投影 Namespace、ResourceQuota、LimitRange、RoleBinding、NetworkPolicy，并向 W2 回报实际状态；只打标签、从不删除 Namespace 或 PVC |
| `admission` | 校验受管 Namespace 内的 Pod / Deployment / ReplicaSet / StatefulSet / DaemonSet / Job 及 `pods/binding`、`*/scale`、`pods/ephemeralcontainers` 子资源；固定规则本地判定，动态授权查 W2，失败即拒绝 |
| `all` | 两种角色同进程运行（试点默认） |

## 构建与测试

```sh
go vet ./...
go test ./... -count=1
go build ./cmd/lab-runtime
```

不需要网络；`GOPROXY=off` 即可。

## 运行

```sh
lab-runtime --mode=all --listen=:9443 \
  --tls-cert=/var/run/lab-runtime/tls.crt --tls-key=/var/run/lab-runtime/tls.key \
  --state-url=http://lab-policy.../internal/v1/runtime/desired-state \
  --decision-url=http://lab-policy...
```

参数见 `cmd/lab-runtime/main.go`。`--allow-human-admins` 默认关闭；打开后 `system:masters` 仍要通过
全部静态规则与后端判定，只用于排障。

`LAB_RUNTIME_FIXTURE_ALLOW=1` 仅在本地隔离测试中使用，会把决策提供者标记为 `static-fixture`。

## 期望状态

见 `deploy/lab-runtime/samples/desired-state.example.json`。关键点：

- `user_id` 是 Coder 不可变 UUID，Namespace 由它派生为 `coder-u-<uuid>`，不接受外部传入。
- 单位：CPU 为整数 millicores，内存/存储为整数 bytes，GPU 为整卡。
- `quota.gpu_total` 必须等于 `gpu_standard + gpu_premium`；Kubernetes ResourceQuota 只能表达总数，
  分池额度由准入按 W2 判定执行。
- `home.claim`、`home.uid` 由 W1 登记，模板只引用。

## 准入规则

固定规则（`internal/admission/static.go`，均有单元测试）：

- 禁止 `spec.nodeName`、`metadata.name` 节点亲和、控制面/管理节点选择。
- 禁止 hostNetwork / hostPID / hostIPC / shareProcessNamespace / hostPort / hostPath / 其它卷类型。
- 禁止 privileged、特权提升、可写根、root、额外 capability、非 RuntimeDefault seccomp、raw block device、不安全 sysctl。
- 禁止 Kubernetes API Token（`automountServiceAccountToken=false`，仅默认 ServiceAccount）。
- 只允许整卡 GPU、已知扩展资源、requests ≤ limits、整卡型号与 `runtimeClassName: nvidia` 一致。
- toleration 只允许 `lab.example/pool` + `Equal` + `NoSchedule`，且值必须等于请求池；禁止通配与控制面 taint。
- Deployment 必须 `replicas ≤ 1`，且不允许 RollingUpdate 产生 maxSurge。
- 卷只允许 PVC/emptyDir/configMap/secret/downwardAPI/projected/ephemeral；PVC 与 StorageClass 由 W2 约束白名单校验。

动态规则：owner、workspace、pool、GPU 型号、额度、Grant 均由 W2 决策接口判定；准入只读、不扣减。
