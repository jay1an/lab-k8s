# W5 R26 镜像 QA

2026-11-27，新加坡时间。W1 源 ref `9220f1c`，中央 `608cfa3`；handoff
`/home/jay1an/coder/development/target/review-r26/image-handoff.json`。

只读核验，未重新下载/构建、未 sudo/真实节点导入/集群/账号/Secret/工作区启停。

## 镜像引用与平台

| 项 | 值 |
| --- | --- |
| OCI 归档 | `/home/jay1an/coder/target-r26/cpu-dev-diag.oci.tar`，**1745814528 bytes** |
| 归档 manifest | `sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737`（`index.json` 唯一 manifests 项，blob 存在） |
| 归档 config | `sha256:3b6ad56f61622f525956fca495f91553713322ddc97be92ff2abf0359c3cfd07`，linux/amd64，USER 1000 |
| 缓存 tag | `lab.local/cpu-dev-diag:r26`，ID `3b6ad56f6162`；config `User=1000`、amd64/linux |
| 缓存 manifest digest | `sha256:fde8b876…`（buildah 导入后的未压缩 manifest） |

**固定 digest 引用不成立（blocked）**：`buildah inspect --type image
lab.local/cpu-dev-diag@sha256:9dac…` 返回 `image not known`；缓存 tag 的 manifest 是
`fde8…`。归档 manifest 的 config/diff_ids 与缓存 tag 的 config/diff_ids **完全相同**
（20 层），内容等价，但 tag 不是归档 manifest 的字节引用。若部署按 handoff 的
`@sha256:9dac` 固定引用会被阻塞；按 tag `r26` 可复用。需 W1/统筹确认固定引用方式。

## 运行环境（自有 rootless）

证据目录 `/home/jay1an/coder/target/w5-r26-image/`：
`r11-readonly-image.py`（适配 bind rw）、`run-ns.sh`、`probe.sh`、spec/result/log、
`outer-network.json`、`full-range.*`。

命令（两个 UID 分别；私有 user+net ns，lo up，ping group range 在自有 netns 设置）：

```sh
buildah unshare /bin/sh /home/jay1an/coder/target/w5-r26-image/run-ns.sh \
  /home/jay1an/coder/target/w5-r26-image/spec-31011-first.json
# 31011 second（同 Home 重启）；31012 first（自己的 Home）
```

runc 配置：root readonly=true、User UID/GID=31011 或 31012、capabilities 全空、
noNewPrivileges=true、仅挂自己的 `/home/qa`（rw）和只读 probe、tmpfs `/tmp`；
无主机/真实集群挂载。

## 结果

### 通过

- UID/GID **31011/31011** 与 **31012/31012** 实际生效；`CapEff=0000000000000000`、
  `NoNewPrivs=1`；
- 根只读：写 `/usr/local/bin/w5-probe`、`/etc/w5-probe` 均 `ROOT_READONLY_OK`；
- 自己的 Home 与 `/tmp` 可写；31011 第二次启动读到 `PERSIST_VALUE=persist-31011`，
  同 UID 重启保留；31012 自己的 Home 独立写入；
- 私有 netns 中 `ip addr` 仅 `lo`、`ip route` 空、`ss` 无监听；loopback
  `ping -c1 127.0.0.1` 两个 UID 均 `PING_RC=0`；
- 工具：`ip`/`ss`/`ping`/`dig`/`nslookup`/`host` 存在；Python 3.13.5；venv 创建并
  `VENV_OK`；code-server 4.145.2（Code 1.145.2）；Jupyter 4.6.6；
  `codex-cli 0.170.0`、`claude 2.1.327`、`dsh 0.2.2-rc.1` 在提供
  `LAB_WORKSPACE_ID` 后 `--version` 通过；未触发在线升级（无路由，DISABLE 环境）；
- `ping` 是 unprivileged group-range 方式通过，**未**给容器加 NET_RAW/NET_ADMIN。

### 失败 / blocked

1. **固定 digest 引用 blocked**：缓存 tag manifest `fde8…` ≠ handoff 归档
   `9dac…`；`@sha256:9dac` 在本地缓存不可解析。tag 内容/config/diff_ids 与归档一致，
   但 digest 固定引用不成立。
2. **实际 Pod 组范围不能完整复现（blocked）**：实际 K8s Pod
   `ping_group_range=0 2147483647`；rootless 用户命名空间只映射 65536 个 GID，
   写 `0 2147483647` 得到 `echo: I/O error`（`full-range.err`），只能设
   `0 65535`。该范围覆盖 31011/31012，loopback ping 通过；**不能声称完整实际 Pod
   范围已验证**。
3. 私有 netns 无 DNS resolver/hosts 记录（`getent hosts localhost` rc=2），DNS 工具存在
   但未解析；无外部/PC/跨 Pod 网络，本轮只证明 loopback。
4. `codex` 在未给 `LAB_WORKSPACE_ID` 时按设计拒绝（首次 31011 日志），给合成 QA UUID
   后版本通过；真实 Pod 的可信 workspace 输入不在本机复现。
5. 无 `sudo` 主机网络/真实节点运行时，只读根与 namespace 结论仅来自该 rootless
   runc 配置；未验证集群 containerd 实际运行参数。

## 结论

镜像内容、平台、UID/GID、只读根、cap drop/no-new-privs、Home/tmp 可写与同 UID 重启保留、
loopback ping、Python/venv/VSCode/Jupyter/三 Agent 可执行性在本机 rootless 私有 namespace
通过。**固定 OCI digest 引用**和**实际 Pod 全组范围 0..2147483647** 两项 blocked；不得把
tag 内容等价写成 digest 引用通过，也不得把 loopback 写成 PC/跨 Pod/外网通过。真实节点
containerd 运行参数和网络策略仍待统筹现场验证。
