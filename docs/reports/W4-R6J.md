# W4 R6J：构建溯源与渲染失败关闭

日期：2026-11-14（新加坡时间）。分支 **`worker/w4-round6-joint`**，工作树
`/home/jay1an/coder/worktrees/w4-round6-joint`，基线 **`coordination-round6-joint-review-v1`**
（tag 对象 `2f450e5`，检出提交 `7ebe39a`）。

| 提交 | 内容 |
| --- | --- |
| `83050c8` | 溯源/打包/渲染失败关闭修复与真实脚本回归 |
| 本报告提交 | `docs/reports/W4-R6J.md` |

中文、fixture 隔离、nginx 布局、路由均保持；未重做截图，4190 未停止或替换。

## 1. 溯源缺陷与修复

**缺陷**：`write-build-metadata.mjs` 以 `web/lab-portal` 为 cwd，却把
`web/lab-portal` 当作相对 pathspec，实际检查了不存在的嵌套目录；真实脏 `App.tsx`
被记录为 `dirty=false`，源码恢复后 `package-release` 仍接受该 metadata。

**修复**：

- 通过 `git rev-parse --show-toplevel` 找到仓库根，在仓库根执行
  `git status --porcelain -- web/lab-portal deploy/lab-portal-candidate`；
- 存在 Git 时 `PORTAL_SOURCE_REF` 必须等于当前 HEAD，**不能绕过 dirty 检查**；
- 无 Git（容器构建）时记录 `git_available=false`、`source_verified=false`，
  自报 ref 只作为构建输入边界，不冒充已验证来源；
- `package-release` 要求 `source_verified=true` 且 `dirty===false`，再校验
  HEAD、lockfile/nginx/Dockerfile、全部产物 hash。

## 2. 渲染失败关闭

`validate-candidate.mjs` 不再把渲染错误 catch 成“工具不可用”：

- `kubectl` 缺失 → 直接失败；
- `kubectl kustomize` 非零退出 → 失败并输出 stderr；
- 渲染输出为空、文档缺 apiVersion/kind/metadata.name、缺少
  Namespace/Deployment/Service/NetworkPolicy 任一对象 → 失败；
- 默认模式要求镜像 digest 与网关来源已解析，否则退出 1（但仍写出非空渲染供排查）；
- `--review` 只允许“明确未填的部署输入”，仍必须渲染成功、结构完整、写出非空清单；
  语法/渲染失败在 review 下同样失败。

## 3. 实际回归（真实脚本，不是单元夹具）

脚本：`deploy/lab-portal-candidate/scripts/regress-release.mjs`（临时 Git 夹具 + fake kubectl +
真实 kustomize），退出 0，14 项 PASS：

```
clean build writes metadata
clean metadata verified/not dirty
dirty product build records dirty=true
old dirty metadata rejected after source restore
clean rebuild after restore
clean verified build packages
manifest source_ref equals git HEAD
dirty deploy input records dirty=true
PORTAL_SOURCE_REF cannot override git HEAD
missing kubectl fails closed
kustomize failure fails closed
empty render fails closed
real kustomize review succeeds（非空清单，含四类对象）
unresolved inputs fail default mode
```

统筹探针：

```sh
python3 scripts/review/r6f-candidate-probes.py --repo <worktree> --section portal
# 3 passed / 0 failed

python3 scripts/review/r6-candidate-probes.py --repo <worktree> --section portal \
  --nginx /home/jay1an/coder/development/target/review-round6/nginx/root/usr/sbin/nginx
# 6 passed / 0 failed
```

## 4. 精确 ref 与发布包

在干净提交 `83050c8c74d7a30c39e8a4a3583cbff5a6e022fa` 上运行：

```sh
npm run check          # 45 passed / 17 skipped；正式构建 + metadata + bundle 检查通过
npm run package:release
```

- 包目录：`target/lab-portal-release/html/`
- manifest：`target/lab-portal-release/manifest.json`
- source_ref：`83050c8c74d7a30c39e8a4a3583cbff5a6e022fa`
- environment `production`、fixture `false`
- metadata：`git_available=true`、`source_verified=true`、`dirty=false`
- 文件 hash：

```
b41cfcf66e775b3c36bafab65315e6fcd6b846928e949ec4a30cdde6c6923246  assets/index-IjiqZ2Gh.css
9a13cb6c1e1514dc0e51178f5cd7776baf56d31429cf55c0e8099a2c3eef51b8  assets/index-WAlM-OsM.js
ee21c82413e645d1b72a9fc69fed44b92dc97a14f43fed488bf65c6cba6febc3  assets/index-WAlM-OsM.js.map
664523f7a0bf810fba11e042c3edbe06833fe25888bf3f31003f56f4cbe7b62b  build-metadata.json
2ea5b1013ec01397d28ad704d9f04081462001f869a501d2e9f08bc924a31023  index.html
```

## 5. nginx（保留通过项）

用用户提取的普通用户 nginx，按发布布局启动：

- `web/lab-portal/dist`：`/healthz` 200、`/lab/` 200、`/lab/resources` 200、
  JS 200（immutable）、`/lab/missing.js` 404、`/` 404、`/index.html` 404、index no-store；
- `target/lab-portal-release/html`：同上，退出 0。

## 6. 未执行

- 镜像构建/推送与 digest（未固定；`REPLACE_WITH_IMMUTABLE_IMAGE` 仍为占位，默认校验拒绝）；
- Kubernetes apply/命名空间创建、网关/Caddy/DNS/TLS 现场核对；
- 真实 Coder 登录 201 Cookie/CSRF、5 位密码路线（W2 实测）；
- 真实终端/IDE/SSH 与真实资源数据。
- 4190/4185 及其他服务未停止或替换。

## 7. 回滚

回滚 `83050c8` 恢复上一版脚本；发布包在忽略的 `target/`，删除候选目录不影响现有
`lab-portal`、Coder、Policy、数据库或用户数据。
