# W3 R8B：最终清单三项收口

状态（2026-11-16）：**三项全部关闭；未 apply、未导入、未改 DNS/TLS/网关。**
继续 `worker/w3-round6-joint`，安全合入中央 `coordination-round8-bundle-review-v1`
（`fee4203`，产品 `2a42ba9`），合流提交 `4df0741`，本轮提交 `ba9a829`。

| 项目 | 值 |
| --- | --- |
| 分支/工作树 | `worker/w3-round6-joint` / `/home/jay1an/coder/worktrees/w3-round6-joint` |
| 合流 | `4df0741`（merge `fee4203`） |
| 本轮提交 | `ba9a829` |
| 复现用 fixture | `target/review-round8p/execution-7ce018a0`（本 checkout 内） |
| 联合 bundle 结果 | `target/review-round8x/joint-22d373c1/review.json`（4 通过 / 0 失败 / 1 待现场） |

## 1. existing Secret 证据核对 key

`--existing-objects` 的 Secret 条目现在带 `keys` 清单（只列 key，不含 value）：

- 每个 `secretKeyRef` 的 key 必须在证据 `keys` 中；`wrong-key` 证据被拒绝，不写 `stage-A.yaml`；
- `envFrom` 与整卷 Secret 没有显式 key，按证据对象本身核验（不再要求凭空列出全部 key，
  否则合法的 `lab-idp-tls` 整卷挂载会被误拒）；
- Namespace 必须存在（bundle 内或证据），namespace/name 不匹配同上阻断；
- 过程不读取集群 Secret，也不要求输入明文 value。

## 2. 失败不留旧可执行文件/旧绿色 PLAN

输出生命周期前移到参数/来源校验之前：

- `render-platform.sh` 在解析出 `--out/--stage` 后立即删除 `stage-<X>.yaml` 与 `PLAN.json`，
  再检查 sources 是否存在；因此先用好输入成功、再指定不存在 sources 时 exit 2 且无残留；
- `render-pilot.sh` 按 stage 删除 `pilot-base.yaml` / `pilot-admission.yaml` / `pilot-bundle.yaml`，
  TLS 拒绝与早期失败同样清空；只删本阶段自己的文件名，不动目录或其它运行产物。

实测：full 先成功（apply=yes）后错误 tls-dir（bad=1，apply=no）；platform 先成功再坏 sources，
目录内没有 `stage-A.yaml`、也没有上次的 `PLAN.json`。

## 3. Policy public 8099 显式放行

`deploy/coder-candidate/network/pilot-network.yaml` 新增 `lab-policy-public-ingress`：
namespace `lab-policy`、`podSelector app.kubernetes.io/name=lab-policy`、
仅 `10.0.0.179/32 → TCP 8099`。8100 未放开，也没有整段 LAN。

联合 bundle 检查在**最终实际对象**上评估该规则：
`policy-public-has-explicit-gateway-allow-rule` 通过（gateway 10.0.0.179、port 8099）。
这仅是显式规则检查，不是抓包连通证明；NAT/CNI 改写后的源地址需在联合窗口核对，
文档已写明不能因规则存在就宣布网络已放通。

## 4. 说明同步

- 阶段 C 显式复用阶段 A 的 `--tls-dir target/certs`，不重新生成第二个 CA，保证运行中的
  Runtime Secret 与 3 个 `caBundle` 同源；
- Coder 到 HTTPS issuer 的 443 路径保持“待现场验证”（DNS、CA 信任、host 路由、同节点例外、
  CNI 行为），不因无显式规则就断言被拒，也没有关闭 TLS 校验；
- 已通过的 OIDC-only patch 合并、Caddy 三分流、回滚顺序均未改动。

## 5. 独立复现结果

按提示词把中央 `r8p-execution-probes.py` 与 `r8x-joint-bundle-probes.py` 原样复制到本工作树
`scripts/review/`（判据未改）并运行：

```text
python3 scripts/review/r8p-execution-probes.py
  → 11 passed, 0 failed；fixture target/review-round8p/execution-7ce018a0

python3 scripts/review/r8x-joint-bundle-probes.py \
  --execution-fixture .../target/review-round8p/execution-7ce018a0
  → complete-synthetic-inputs-render-positive        PASS
  → existing-secret-evidence-must-have-required-keys  PASS
  → missing-source-removes-previous-apply-file        PASS
  → policy-public-has-explicit-gateway-allow-rule     PASS
  → coder-https-issuer-path-needs-live-verification   unverified（信息性，待现场）
  → 4 passed / 0 failed / 1 unverified
```

合成输入（镜像摘要、私有 Secret 证据、TLS）全部标记为合成，仅用于正对照；**没有集群部署**。

## 6. 文件与 hash

| 文件 | sha256 |
| --- | --- |
| `deploy/coder-candidate/platform/render-platform.sh` | `af6f6df1a84880d550c3235534a01d30c35cbb0bd7da1aa9c02a51441491973b` |
| `deploy/coder-candidate/network/pilot-network.yaml` | `4698c3a1c5b507a584b3daca439206d4bb7dd029cc6a7ff73001b902aa3ccff2` |
| `deploy/lab-runtime/render-pilot.sh` | `0d7a047bd630c7836b723797d2a57f308f32dfc727d0018961455c956234c442` |

## 7. 未执行与仍缺

未执行：apply/server dry-run、镜像导入、真实库/账号、NFS/硬配额、DNS/正式证书/网关写、
真实终端/IDE 实连。

仍缺（联合窗口输入）：W2/W4 的真实镜像摘要（policy/keycloak/portal 仍为 `REPLACE_*`）、
`lab-runtime-policy-token` 与身份 bootstrap/RO token 的实际来源、候选 DNS/正式 TLS、Caddy 路由、
NAT 后网关源地址核实。最终发布 ref 由统筹冻结后定版；本报告不声称平台已部署。
