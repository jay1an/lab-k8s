# W4 R50 第五轮：DAV 调度、镜像摘要与 Cloud DNS

日期：2026-12-19。源码提交 **`11a8e8f4`**；起点 **`28082233`**。只读参考中央
`96ff1681`、`COORDINATOR-R50-PREFLIGHT.md`、`docs/coordination/workers/r50-exchange-05/README.md`
及原 fixtures。只改 `deploy/coder-candidate/r50/cloud/` 与本报告；未改中央脚本、
W1/W2/W3、论文、门户或其他对象；未操作真实集群、NAS、正式账号、凭据或用户数据，
未发布、未推送。

## 本轮改动

### 1. 计算节点与受控镜像

- Deployment Pod 模板显式增加：

  ```yaml
  nodeSelector:
    lab.example/role: compute
  ```

  不使用 `nodeName`；生成器、`verify` 和样例都检查该 nodeSelector。原有 `/data`
  `subPath=files`、NFSv4 精确来源、generation 标签、稳定 selector、UID/0700、
  非 root 与现有安全限制保留。
- `image` 必须是受控仓库
  `lab.local/lab-exchange-dav@sha256:<64 位小写 hex>`。占位符、浮动标签、大写/短
  摘要、其他仓库均被拒绝；manifest 还要求容器镜像等于已验证的 plan 镜像。
- 测试及生成样例使用 64 个 `b` 的合成摘要，并在 `options.active.json` 设置
  `"image_test_only": true`、plan 和 Deployment/Pod 模板写
  `lab.example/image-test-only: "true"`，明确标明仅供测试。实际发布必须换成真实
  非特权镜像摘要并令 `image_test_only` 为 false；合成摘要不可用于真实部署。
- 重新生成 `examples/fixture-nc-1` 和 `options.active.json`。

### 2. Cloud 最小 DNS 出站

- 保留 cloud NetworkPolicy 原有 `app=nextcloud` Pod 选择和到本用户 DAV/8443 的
  egress 项；在同一对象的 `egress` 中追加独立 DNS 项：

  ```yaml
  to:
    - namespaceSelector:
        matchLabels:
          kubernetes.io/metadata.name: kube-system
      podSelector:
        matchLabels:
          k8s-app: kube-dns
  ports:
    - {protocol: UDP, port: 53}
    - {protocol: TCP, port: 53}
  ```

  同一 peer 同时要求两个 selector，端口仅 UDP/TCP 53。cloud Pod selector 强制包含
  `app: nextcloud`；不接受空/仅 Namespace selector。
- DAV NetworkPolicy 的 egress 仍为空；没有给 DAV、全网或其他 Pod 增加 DNS 或出网
  权限。既有 8443 ingress/egress 选择和端口保持不变。
- `verify` 检查 DNS 项缺失、peer 放宽、端口错误、cloud selector 变化、DAV egress
  被扩大等；实际生成的 deployment/cloud policy 样例已由测试读取。
- 没有改中央已知的 default-deny 或 lab-cloud 既有对象；这是受控发布器生成的候选
  NetworkPolicy，仍须由统筹按正式流程复核和应用。

### 3. Nextcloud 生产接线说明

- **证书 SAN**：必须为精确的
  `exchange-dav-<storage_id>.<namespace>.svc` DNS SAN，由内网 CA 签发；不接受 IP、
  短名、通配符、其他用户服务名。Nextcloud 的 `host`、`root`、`secure=true`、
  `tls_verify=true` 固定。
- **CA 信任**：只信任该内网 CA 链；不允许 `verify=false`。若 Nextcloud 的公共 bundle
  不能隔离，优先建立单独的内部 CA bundle/受控配置，不能关闭验证。
- **代理例外**：只有 Nextcloud 已有 HTTP 代理时，才把精确 DAV 服务名写入
  `proxyexclude`，保留既有条目；不能用 `*`、`.svc` 或集群 CIDR 放宽。代理例外不
  绕过本地地址限制。
- **本地地址策略**：生产保持 `allow_local_remote_servers=false`，禁止全局改为 true、
  禁止对所有请求打开 `allow_local_address`、禁止把 OIDC 条件例外扩大到 DAV。
  `.svc` 会解析到私有地址，当前 Nextcloud 34 `files_external` 的 DAV
  `fopen`/上传路径经过 Nextcloud HTTP 客户端，没有 per-mount/per-host 本地地址
  开关；因此生产启用前仍需一个经评审的窄范围能力（仅对当前用户固定 DAV 服务名、
  仅 Files External 请求允许本地地址，或等价的不经过本地地址限制的受控设计），并
  验证其他外部地址仍被拒绝。该能力未在本轮实现，R50 在完成前保持关闭。
- **轮换/撤销**：TLS 证书用同一内网 CA 重签精确 SAN，先部署新证书/Secret 再切换；
  内网 CA 轮换必须先安装新 CA、验证新链再移除旧 CA；不能关闭 TLS 校验。Basic 凭据
  用 `exchange_ctl rotate` 推进 generation 后，以受控 OCC 更新该用户 mount 并回读
  验证；`revoke` 后移除 mount、停 DAV 并保留 PVC、`files` 和备份。
- 隔离测试为了回环 Nextcloud 临时设置 `allow_local_remote_servers=true`、临时 CA
  与本地端口；该设置只属于测试，不能复制到生产。此说明写入了本目录 README 与
  examples README。

## 验收结果

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd deploy/coder-candidate/r50/cloud && bash test-local.sh)
git diff --check 28082233 HEAD
```

- `test-local.sh`：退出 **0**；Python **18 tests OK**，耗时 **51.515 秒**。
- 独立 `go test ./... -count=1`：退出 **0**；`go test ./internal/exchange -v`
  **17 个 Go 测试全部 PASS**；`go vet ./...` 退出 **0**；`gofmt -l` 无输出。
- Nextcloud 隔离回归：原有双向写入、停工作区读取、撤权、health 503、删除 mount、
  PVC 保留及 rollback 均通过；首次读取 200，显式 refresh **0.251 秒**。所有原有
  挂载/权限和 generation/selector 用例均复测。
- 新增反例实际运行并通过：
  - 占位符、浮动标签、大写摘要、非受控仓库、合成摘要缺少 test-only 标记；
  - 缺失 nodeSelector、container 浮动镜像；
  - cloud DNS 项缺失、peer 去掉 kube-dns podSelector、Namespace selector 放宽、
    UDP/TCP 53 端口错误或只保留 UDP；
  - 既有 DAV egress 为空、8443 目标 selector 和原 cloud 8443 项保持。
- 本地 `git diff --check 28082233 HEAD` 在报告提交后最终复跑，退出 **0**。
- 本轮按任务只做本地模块测试；跨工作树合流、真实双节点调度和集群 NetworkPolicy
  apply 仍由统筹执行。

## 对接产物

- [`tools/exchange_ctl.py`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/tools/exchange_ctl.py)：
  `nodeSelector`、镜像摘要/test-only 标记、cloud DNS egress 生成与验证。
- [`tests/test_exchange_ctl.py`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/tests/test_exchange_ctl.py)：
  上述正反例与原有 generation/selector/挂载用例。
- [`examples/options.active.json`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/examples/options.active.json)：
  64 个 `b` 合成测试摘要及 `image_test_only: true`。
- [`examples/fixture-nc-1/manifests/deployment.yaml`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/manifests/deployment.yaml)：
  compute nodeSelector、test-only 注解、不可变镜像、subPath/generation 契约。
- [`examples/fixture-nc-1/manifests/networkpolicy-cloud.yaml`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/manifests/networkpolicy-cloud.yaml)：
  保留 8443 项并追加同 peer 的 DNS UDP/TCP 53。
- [`README.md`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/README.md) 与
  [`examples/README.md`](/home/jay1an/coder/worktrees/w4-round6-joint/deploy/coder-candidate/r50/cloud/examples/README.md)：
  Nextcloud 生产 SAN/CA/代理/本地地址/轮换撤销说明与测试标记。

## 未测与剩余事项

- 没有真实集群 apply、scheduler 绑定、实际 nodeSelector 调度或 NetworkPolicy/DNS
  生效测试；cloud DNS 规则只在生成对象和本地验证中检查。真实双节点复验由统筹负责。
- 没有用实际生产镜像构建/摘要部署：样例有意使用 64 个 `b` 的合成测试摘要；
  镜像摘要需由发布链提供，W3 独立绑定允许镜像。未验证镜像拉取。
- 没有运行 W3 的完整 DAV 发布准入、允许镜像绑定、nodeSelector/cloud NetworkPolicy
  联合验证；跨树组合由统筹完成，W4 未改其他工作树。
- 没有验证真实内网 CA、Nextcloud 代理、`proxyexclude` 或生产本地地址策略。当前
  Nextcloud 34 缺少 per-mount 本地地址开关；生产窄范围例外尚未实现，必须完成并经
  评审后才可考虑启用 R50。
- 未验证真实 Nextcloud 正式数据库/账号、真实工作区停机和恢复、容量/备份恢复；
  上述隔离测试仍使用临时 SQLite、临时 CA、回环端口和合成 `nc-1`/`nc-2`。
- W1 初始化/备份、W2 身份/撤权、W3 Runtime/准入仍按各自第五轮提交和统筹联调；
  本报告只覆盖 W4 调度、镜像、cloud DNS 与生产接线说明。

## 回退方式

1. 代码回退：`git revert 11a8e8f4`（再回退本报告提交）恢复上一轮 manifest。回退会
   移除 nodeSelector、镜像摘要限制和 cloud DNS 项：前者会被 W3 拒绝，声明的新镜像
   也无法部署，cloud 将再次无法解析 `.svc`。不能只回退 DNS 项而保留未验证的出网扩大。
2. 现场发布回退：撤销该用户 DAV 部署/Service/NetworkPolicy 和 Nextcloud external
   storage，保留 `exchange-<storage_id>` PVC、PV、`files` 数据及 W1 备份；不要删除
   home、公共库、论文或非试点对象。
3. 不得以全局打开 `allow_local_remote_servers`、关闭 TLS 校验、设置全网/通配 egress
   或删除 DNS 规则来修复连接失败；先取得真实的 CA/SAN、代理、本地地址例外和
   NetworkPolicy 现场证据再重新评审。
4. 合成测试镜像（64 个 `b`）只能用于隔离测试；实际发布回退后仍须由受控构建提供
   真实不可变摘要。W1/W2/W3 的状态按各自回退流程处理，不在 W4 内越权。
