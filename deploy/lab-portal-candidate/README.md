# lab-portal-candidate

W4 的正式静态发布输入：可重建 dist、文件哈希 manifest、非 root 只读根容器定义、离线可渲染的
Kubernetes 清单与同源路由表。**本目录只是候选材料：镜像未构建、未部署、未改网关/DNS/TLS。**
`lab-portal`（含 Keycloak 等）是另一套现有服务，本候选只使用新的 `lab-portal-candidate` 命名空间，
不覆盖、不复用其账号或 Secret。

## 组成

| 文件 | 用途 |
| --- | --- |
| `Dockerfile` | 两阶段构建：Node 22 构建 → nginx-unprivileged 运行（uid 101） |
| `nginx.conf` | 监听 8080、只服务 `/lab/`、`/healthz`、SPA 回退、缓存与安全头 |
| `k8s/` | Namespace、Deployment、Service、NetworkPolicy、kustomization |
| `ROUTING.md` | 同源最长前缀路由、登录/Cookie 交接、环境标识 |
| `scripts/package-release.mjs` | 复制 dist 到 `target/lab-portal-release/`，生成 manifest 与哈希 |

## 构建（需先提交，保证 source ref 可追溯）

```sh
cd web/lab-portal
VITE_CODER_ACCESS_URL='https://coder-candidate.lab.internal' \
VITE_CODER_APP_HOSTNAME='*.apps.coder-candidate.lab.internal' \
VITE_PORTAL_ENV=production \
VITE_ALLOW_FIXTURE=false \
npm run build            # 含契约/fixture/类型/生产包检查
npm run package:release  # 生成 target/lab-portal-release/{portal,manifest.json,hashes.txt}
```

`npm run build` 末尾的 `check-production-bundle.mjs` 会拒绝包含演示账号/节点、开发会话 token
或 fixture chunk 的产物；正式构建即使收到 `?mode=fixture` 也不会加载演示数据。

`VITE_PORTAL_ENV=review` + `VITE_ALLOW_FIXTURE=true` 只用于评审/演示构建（例如 4190 和本机 4185），
必须同时显示评审/演示横幅，不能进入候选镜像。

## 容器

```sh
docker build -f deploy/lab-portal-candidate/Dockerfile -t lab-portal-candidate:<git-sha> .
```

- 本环境**没有执行镜像构建**，也没有可用的宿主 Docker/containerd socket；因此不提供 digest。
- 发布流水线必须固定 `tag@sha256` 并替换 `k8s/deployment.yaml` 中的
  `REPLACE_WITH_IMMUTABLE_IMAGE`；该占位符不是可部署结果，未解决输入时入口应拒绝执行。
- 容器以 uid 101 运行、根文件系统只读、丢弃全部 capabilities，`/tmp`、`/var/cache/nginx`、
  `/var/run` 使用 emptyDir；健康检查 `/healthz`。

## 离线渲染（不 apply）

```sh
kubectl kustomize deploy/lab-portal-candidate/k8s > target/lab-portal-candidate.yaml
```

渲染只验证 YAML/标签/选择器，不代表准入或调度通过。

## 部署（联合验收时由用户/统筹执行）

前置输入：

1. 不可变镜像 digest（替换占位符）。
2. 网关命名空间 label（NetworkPolicy 的 `ingress-nginx` 是建议值，由 W3 按现有入口确认）。
3. 公开主站 origin 与 app wildcard（W2/W3/W4 同一组值）。
4. 网关路由按 `ROUTING.md` 接线；TLS/证书由 W3。

步骤（示例，未执行）：

```sh
kubectl apply -f target/lab-portal-candidate.yaml
kubectl -n lab-portal-candidate rollout status deploy/lab-portal-candidate
curl -fsS http://<portal-service>:8080/healthz
```

## 回滚

- 删除本候选命名空间中的 Deployment/Service/NetworkPolicy 与 Namespace 即可；不影响 `lab-portal`、
  Coder、Policy 或数据库。
- 网关路由回退到旧入口；不删除用户 Home/PVC/数据库，不关闭准入 gate。

## 未完成

- 镜像未构建、digest 未固定；未推送任何 registry。
- 未部署、未创建命名空间、未改网关/DNS/证书；未做真实浏览器登录回跳与终端/IDE 验收。
- 候选域名与端口为示例输入，需 W3 依现有发布方式确认。
