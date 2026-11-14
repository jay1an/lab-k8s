# W4 R6F：修正静态发布路径与构建溯源

日期：2026-11-14（新加坡时间）。分支 **`worker/w4-round6-fixes`**，工作树
`/home/jay1an/coder/worktrees/w4-round6-fixes`，基线 **`coordination-round6-review-v1` = `e43084e`**
（含 R6 四方提交与统筹验收）。

| 提交 | 内容 |
| --- | --- |
| `96bb599` | nginx 布局、构建元数据/打包器、路由与候选校验修订 |
| 本报告提交 | `docs/reports/W4-R6F.md` |

## 1. 结论

- **实际 404 已修复**：用用户在 `/home/jay1an/coder/development/target/review-round6/nginx/root/usr/sbin/nginx`
  提取的普通用户 nginx，按发布布局启动，`/healthz`、`/lab/`、`/lab/resources`、JS 资产全部 200；
  缺失资产、`/`、`/index.html` 均为 404；index no-store、assets immutable。
  统筹探针 `--section portal` 由此前 3/6 变为 **6/6 通过**。
- **构建溯源修正**：构建时写 `dist/build-metadata.json`；打包器只接受与它完全一致的构建，
  拒绝旧 dist 贴新 ref、脏树、占位/非法 URL、环境/fixture 错误、配置或产物 hash 变化。
- 路由改为 Coder 3000、Policy 公共 `lab-policy-public:8099`、内部 8100 不对外；
  NetworkPolicy 不再假设 ingress-nginx，使用显式网关输入并默认拒绝未解析部署。
- 中文、正式 fixture 隔离、登录 handoff 保持；镜像仍未构建，digest 待发布流水线固定。

## 2. nginx 布局根因与修复

根因：Docker `COPY dist/ /usr/share/nginx/html/` 把产物放在 HTML 根，而旧配置按
`/usr/share/nginx/html/lab/...` 查找，所有门户路径 404。

修复（等价有效布局，探针原逻辑也覆盖）：

- dist 的内容就是 HTML 根；
- nginx `root html`（相对 prefix），容器以 `CMD nginx -p /usr/share/nginx/` 启动；
- `location /lab/` 先 `rewrite ^/lab/(.*)$ /$1 break`，再 `try_files`：
  - `/lab/`、`/lab/resources` 等深链接回退 `index.html`；
  - 资产命中返回，缺失 `=404`，不伪装 SPA；
- `/lab/assets/*` 长缓存 immutable；index no-store；
- `/`、`/index.html`、未知静态文件 404；`/lab` 308 到 `/lab/`；`/healthz` 200。

### 实际非 root nginx 验证

```sh
NGINX_BIN=/home/jay1an/coder/development/target/review-round6/nginx/root/usr/sbin/nginx \
  sh deploy/lab-portal-candidate/scripts/test-nginx.sh target/lab-portal-release/html 18085
```

结果（退出码 0）：

```
200 /healthz
200 /lab/
200 /lab/resources
200 /lab/assets/index-WAlM-OsM.js (immutable)
404 /lab/missing.js
404 /
404 /index.html
200 /lab/ (no-store)
```

只监听 127.0.0.1 高位端口，日志/临时目录在自有 mktemp 下，未安装系统包、未使用 systemd。

统筹探针：

```sh
python3 scripts/review/r6-candidate-probes.py \
  --repo /home/jay1an/coder/worktrees/w4-round6-fixes --section portal \
  --nginx /home/jay1an/coder/development/target/review-round6/nginx/root/usr/sbin/nginx
# 6 passed / 0 failed
```

## 3. 构建元数据与打包

`npm run build` 在 vite 之后写 `dist/build-metadata.json`：

- `source_ref`、`dirty`、构建时间、`environment`、`fixture_allowed`；
- 公开配置（origin/wildcard，正式环境必填，非法/占位拒绝）；
- 输入 hash：lockfile、vite 配置、nginx.conf、Dockerfile；
- 全部产物文件 hash。

`package-release` 只读 metadata，不再接受打包时 env 覆盖；以下全部拒绝：

- 缺 metadata、`dirty=true`、HEAD 与 source_ref 不同；
- 环境非 production 或 fixture 打开；
- 公开配置缺失/非法/含 REPLACE；
- lockfile/nginx/Dockerfile/任一产物 hash 与 metadata 不一致；
- 打包时显式 env 与编译时不同。

实际正向打包（精确 ref `96bb599`）：

- 目录：`target/lab-portal-release/html/`（HTML 根布局）
- manifest：`target/lab-portal-release/manifest.json`
- source_ref：`96bb5999a89ffd0e553e596858a0bb9d6899847e`
- 文件（5）：

```
b41cfcf66e775b3c36bafab65315e6fcd6b846928e949ec4a30cdde6c6923246  assets/index-IjiqZ2Gh.css
9a13cb6c1e1514dc0e51178f5cd7776baf56d31429cf55c0e8099a2c3eef51b8  assets/index-WAlM-OsM.js
ee21c82413e645d1b72a9fc69fed44b92dc97a14f43fed488bf65c6cba6febc3  assets/index-WAlM-OsM.js.map
5f8adfd2174491d57f54c1ba86dd231083906f3031022a6ea854d4124eba1f11  build-metadata.json
2ea5b1013ec01397d28ad704d9f04081462001f869a501d2e9f08bc924a31023  index.html
```

负向验证（均退出 1）：hostname 与 metadata 不符、篡改 dist 文件、脏工作树。
发布包布局用同一 nginx 脚本再次验证通过。

## 4. 路由与 NetworkPolicy

`ROUTING.md` 更新为：

| 路径 | 目标 |
| --- | --- |
| `/`、`/login` | Coder 内部 `http://coder.lab-coder-official.svc.cluster.local:3000` |
| `/lab/` | `lab-portal-candidate:8080` |
| `/api/v2/lab/platform/**`（最长前缀） | `lab-policy-public.lab-policy.svc.cluster.local:8099` |
| `/api/v2/**`、`/api/v1/**`、PTY/应用 WS | Coder `:3000` |
| `*.apps.coder-candidate.lab.internal` | Coder 应用代理 |
| `/internal/**` | 拒绝；Policy 内部 `lab-policy-internal:8100` 不进外部路由 |
| Resources | `lab-resources.lab-resources.svc.cluster.local:18710`（仅 Policy） |

NetworkPolicy 不再写 `ingress-nginx`，改为显式 `lab.example/gateway` 来源占位；
`validate-candidate.mjs` 默认要求镜像 digest、网关来源已解析，否则**拒绝可部署结论**；
`--review` 仅用于离线评审并明确 not-deployable。当前占位符使默认校验失败，这是预期。

## 5. 检查与边界

| 检查 | 结果 |
| --- | --- |
| `npm run check` | 退出 0；45 passed / 17 skipped |
| 正式构建 | JS 292.12 kB（gzip 89.85）；生产包扫描通过 |
| nginx（dist 与发布包） | 布局脚本退出 0；统筹探针 6/6 |
| 打包正/负例 | 正向 manifest 如上；3 类负例均拒绝 |
| kustomize 渲染 | 支持；默认校验因镜像/网关未解析而失败（有意） |

未执行：镜像构建/推送/digest、Kubernetes apply/命名空间创建、网关/DNS/TLS、真实 Coder
登录 201 Cookie/CSRF 与 5 位密码方案（W2 评估中）、真实终端/IDE/SSH、真实资源数据。
4190/4185 及其他服务未停止或替换。

## 6. 回滚

回滚 `96bb599` 即可恢复上一版布局/打包逻辑；候选包与 manifest 位于忽略的 `target/`，
删除候选目录不影响现有 `lab-portal`、Coder、Policy、数据库或用户数据。
