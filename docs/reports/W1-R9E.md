# W1 R9E：可执行发布封装

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`，原分支，产品冻结 `61ebbe4`
- 新发布目录（0700，不可覆盖）：`/home/jay1an/coder/target-r9e/release-20261116T141825`
- 旧包 R9/R9F 均保留；未执行 root、集群写、真实库/NFS、镜像 build/push/import、DNS/TLS/网关

## 两项中央验收

```text
r9-release-probes.py  --release <新包>                 12 passed, 0 failed
r9f-execution-probes.py --release <新包> --source <工作树> \
  --artifacts target-r9/release-4bc09d3-...             9 passed, 0 failed
```

第二项实际执行包内 `tools/package-release.py` 重建新包，并对重建结果再跑 12 项；随后用
本机用户态 nginx 运行**发货的冻结配置**：`/lab/` 首页 200、JS exact body 200、公开
identity-config.json 200、缺失 asset 404、healthz 200。

## 修复

1. **打包器真正重建完整包**：`deploy/platform/release/package-release.py` 从
   `--source`（干净工作树）+ `--frozen-ref` + `--artifacts`（已验证 R9 制品）生成新目录：
   存储共享依赖/wrapper、四服务 context/Dockerfile、identity ConfigMap/挂载 patch、README、
   完整 manifest（components/runtimePack/portal/operatorSteps/packager/toolchain/productTrees）。
   校验产品目录 tree 与冻结一致、输入 SHA、输出不可覆盖，最后全文件 SHA256 复核
   （123 文件，ok=true）。包内保留打包器副本 `tools/package-release.py`。
2. **冻结 Nginx 配置**：context 按字节写入
   `git show <frozen>:deploy/lab-portal-candidate/nginx.conf`，hash `1201c23d…` 与 HTML
   metadata 一致；Dockerfile 用非 root USER101、8080、只读根兼容并以
   `nginx -p /usr/share/nginx/ -g daemon off;` 启动。
3. **README 可用命令**：标准 `sha256sum -c SHA256SUMS`、完整 packager 调用（真实
   source/frozen/artifacts/output）、四个 context 的 build/import 命令；bootstrap/Secret/
   UUID/Home 联合步骤标注来源与门槛。

## Manifest 要点

`sourceRef=4bc09d3…`、`frozenCodeRef=61ebbe4…`、`packagingRef=<封装 commit>`；binary SHA
与 `imageDigest: null` 分列；`productTrees` 为各产品目录实际 tree hash；
`operatorSteps=README.md`、`packager=tools/package-release.py`；identityDelivery 指向
`deploy/portal-identity.yaml` 与 `deploy/portal-identity.patch.yaml`。

## Blocked（准确最后步骤）

镜像 build/import（无用户态 builder，按 contexts 构建后回填真实 digest）、Keycloak 官方
tag/digest 未核验、quota-helper C 编译缺工具链、真实 UUID/UID/project/Secret/CA/DNS。
未伪造 READY、额度或镜像摘要。
