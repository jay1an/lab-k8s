# lab-portal-candidate

W4 的正式静态发布输入：可重建 dist、构建元数据、文件哈希 manifest、非 root 只读根容器定义、
离线候选校验与同源路由表。**本目录只是候选材料：镜像未构建、未部署、未改网关/DNS/TLS。**
`lab-portal`（含 Keycloak 等）是另一套现有服务，本候选只使用新的 `lab-portal-candidate` 命名空间，
不覆盖、不复用其账号或 Secret。

## 布局（R6F 修正）

`dist/` 的内容就是 HTML 根：`index.html`、`assets/…`。门户路径 `/lab/` 由 nginx 内部重写
（`/lab/foo` → `/foo`），**不要求** dist 里存在 `lab/` 子目录。容器以
`nginx -p /usr/share/nginx/` 启动，配置中的 `root html` 因此指向 `/usr/share/nginx/html`。
这与 `COPY dist/ /usr/share/nginx/html/` 的 Docker 布局一致；实际 nginx 验证见下。

- `/lab/`、深链接刷新 → `index.html`（no-store）；
- `/lab/assets/*` → 长缓存 immutable；
- 未知 `/lab/*.js|css|map`、非门户根 `/`、外部 `/index.html` → 404；
- `/healthz` → 200；非 root，只读根，`/tmp`/缓存/run 使用 emptyDir。

## 组成

| 文件 | 用途 |
| --- | --- |
| `Dockerfile` | Node 22 构建（必填公开参数与 source ref）→ nginx-unprivileged（uid 101） |
| `nginx.conf` | 8080、`/lab/` 重写/SPA 回退、缓存、安全头、`/healthz` |
| `k8s/` | Namespace、Deployment、Service、NetworkPolicy、kustomization |
| `ROUTING.md` | 同源最长前缀、登录/Cookie 交接、环境标识 |
| `scripts/package-release.mjs` | 只打包与 `dist/build-metadata.json` 完全一致的构建 |
| `scripts/test-nginx.sh` | 用用户态 nginx 二进制验证发布布局 |
| `scripts/validate-candidate.mjs` | 默认拒绝未解析输入；`--review` 仅供离线评审 |

## 构建（提交后、带公开配置）

```sh
cd web/lab-portal
VITE_CODER_ACCESS_URL='https://coder-candidate.lab.internal' \
VITE_CODER_APP_HOSTNAME='*.apps.coder-candidate.lab.internal' \
VITE_IDP_RUNTIME_CONFIG=true \
VITE_IDP_TRUSTED_ISSUER='https://idp-candidate.lab.internal/realms/lab-candidate' \
VITE_PORTAL_ENV=production \
VITE_ALLOW_FIXTURE=false \
npm run build            # vite build + write-build-metadata + 生产包检查
npm run package:release  # 校验 metadata/HEAD/lockfile/配置/逐文件 hash，再生成 target/lab-portal-release/html
```

`npm run build` 会写入 `dist/build-metadata.json`：source_ref、dirty、环境、fixture 开关、
公开 origin/wildcard、lockfile/vite/nginx/Dockerfile 哈希、全部产物哈希。打包器**只读这份元数据**，
不会用打包时的环境变量改写 hostname 或 source ref；以下情况一律拒绝：

- 缺少 metadata、`dirty=true`、HEAD 与 source_ref 不同；
- 环境不是 production 或 fixture 打开；
- 公开配置缺失/非法/含 REPLACE；
- lockfile、nginx.conf、Dockerfile 或任一 dist 文件与 metadata 不一致；
- 打包时显式给出的 `VITE_CODER_*` 与编译时不同。

`VITE_PORTAL_ENV=review` + `VITE_ALLOW_FIXTURE=true` 只用于评审/演示构建（4190/4185），
不能打包为候选。

## 容器（未构建）

```sh
docker build -f deploy/lab-portal-candidate/Dockerfile \
  --build-arg VITE_CODER_ACCESS_URL='https://coder-candidate.lab.internal' \
  --build-arg VITE_CODER_APP_HOSTNAME='*.apps.coder-candidate.lab.internal' \
  --build-arg VITE_IDP_RUNTIME_CONFIG=true \
  --build-arg VITE_IDP_TRUSTED_ISSUER='https://idp-candidate.lab.internal/realms/lab-candidate' \
  --build-arg PORTAL_SOURCE_REF="$(git rev-parse HEAD)" \
  -t "lab-portal-candidate:$(git rev-parse --short HEAD)" .
```

门户源码、[共享文件清单](../../web/lab-portal/shared-inputs.json)和[接口清单](../../contracts/portal-apis.json)中的文件需要同一版本。修改这些清单时请同时检查 [构建上下文](Dockerfile.dockerignore)。容器构建只记录构建者提供的提交号，正式版本请使用[固定提交构建入口](../../scripts/operations/portal_build.py)。若采用容器发布，需固定 `tag@sha256` 并替换
`k8s/deployment.yaml` 的 `REPLACE_WITH_IMMUTABLE_IMAGE`（占位符不是可部署结果）。

## 实际 nginx 验证（非 root 回环）

```sh
NGINX_BIN=/path/to/extracted/nginx \
  sh deploy/lab-portal-candidate/scripts/test-nginx.sh web/lab-portal/dist 18081
```

脚本按发布布局启动用户态 nginx，检查 `/healthz`、`/lab/`、深链接、JS 资产、
缺失资产 404、`/` 与 `/index.html` 404、index no-store。

## 离线候选校验（不 apply）

```sh
kubectl kustomize deploy/lab-portal-candidate/k8s > target/lab-portal-candidate.yaml
node deploy/lab-portal-candidate/scripts/validate-candidate.mjs --review
```

默认模式要求镜像 digest 与网关来源都已解析；当前 `REPLACE_WITH_IMMUTABLE_IMAGE` 与
`REPLACE_WITH_GATEWAY_NAMESPACE_LABEL` 会使其失败，这是有意设计。`--review` 只允许离线评审，
**不是可部署结论**。网关来源不假设 ingress-nginx；host Caddy 路由需联合验收核对。

## 部署（联合验收时由用户/统筹执行）

前置输入：不可变镜像 digest、实际网关 namespace label、确认后的 origin/wildcard、
按 `ROUTING.md` 接线的网关/TLS。步骤（未执行）：

```sh
node deploy/lab-portal-candidate/scripts/validate-candidate.mjs   # 必须通过
kubectl apply -f target/lab-portal-candidate.yaml
kubectl -n lab-portal-candidate rollout status deploy/lab-portal-candidate
```

## 回滚

- 删除候选命名空间中的 Deployment/Service/NetworkPolicy；Namespace 与候选 PVC/镜像保留，
  不删除旧 `lab-portal`、Coder、Policy、数据库或用户 Home/PVC。
- 网关路由回退到旧入口；不关闭准入 gate、不删除数据。

## 未完成

- 镜像未构建/推送，digest 未固定。
- 未创建命名空间、未 apply、未改网关/DNS/TLS；网关来源与 host Caddy 待联合验收核对。
- 真实 Coder 登录 201 Cookie/CSRF 交接与 5 位密码方案由 W2 评估；门户仅做官方 `/login?redirect=` 跳转。
- 真实终端/IDE/SSH、真实资源数据未验证。

## 溯源与渲染失败关闭（R6J）

- `write-build-metadata` 从仓库根检查 `web/lab-portal` 与 `deploy/lab-portal-candidate` 的
  `git status`；存在 Git 时 `PORTAL_SOURCE_REF` 必须等于 HEAD，不能绕过 dirty 检查。
  无 Git（容器构建）时 metadata 标记 `git_available=false / source_verified=false`，
  自报 ref 只作为构建输入边界记录，不被视为已验证来源。
- `package-release` 要求 `source_verified=true` 且 `dirty=false`；构建后才修改源码/部署输入/
  配置或产物，均拒绝打包。使用旧 metadata 会把旧 dist 贴新 ref 的路径直接拒绝。
- `validate-candidate`：
  - 缺 `kubectl`、kustomize 非零退出、输出为空、文档缺 apiVersion/kind/metadata.name、
    缺少 Namespace/Deployment/Service/NetworkPolicy 任一对象 → **失败关闭**；
  - `--review` 仅允许“部署输入未填写”（镜像 digest、网关来源），仍必须渲染成功并写出
    非空清单；不会把语法/渲染失败当成 review 通过。
- 回归脚本（临时 Git 夹具 + fake kubectl + 真实 kustomize）：

  ```sh
  node deploy/lab-portal-candidate/scripts/regress-release.mjs
  ```
