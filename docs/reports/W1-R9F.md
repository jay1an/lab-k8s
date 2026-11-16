# W1 R9F：完整发布封装

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`，原分支
- 产品冻结 `61ebbe46b60e6b4eb915403dc85d5af5382cbe85`；封装 ref
  `4bc09d3442b6d44f006142c0e18d56df3d5f8f98`；两 ref 产品目录 tree 一致
  （逐目录校验），全树 `0887cc909310bce34deb9c659f063e483815341b`
- **发布目录**：`/home/jay1an/coder/target-r9f/release-20261116T134342`（0700，不可覆盖，保留 R9 旧包）
- 未执行 root、集群写/server dry-run、真实库/配额/NFS、镜像 build/push/import、DNS/TLS/网关

## 验收（中央 r9-release-probes.py 原样）

```text
passed 12, failed 0
```

含：冻结 tree 正例、SHA 覆盖（151 文件，bad=0）、4 个 amd64 可执行 binary、
runtime-pack verify、三 provider 真正离线 init、production Portal
（dirty=false、source_verified、ref 匹配）、公开 logout JSON 与导出逐字一致、
**storage 自包含 `--help` exit 0**（无继承 `LAB_STORAGE_REPO`、包外 cwd）、
四服务/Portal build context、Portal identity ConfigMap + 单文件只读挂载、
operatorSteps/packager 存在、image digest 全部 null。

## 本轮新增

1. **存储自包含**：包内 `scripts/storage/` + `lab-storage/lab_storage`，
   入口 `lab-storage/run-storagectl`（设置包内 `LAB_STORAGE_REPO`），不依赖源码
   checkout/工作树。manifest `entrypoint` 指向它。`quota-helper.c` 仍因无 cc/zig
   未编译，标记 blocked（源码随包）。
2. **镜像上下文**：`contexts/{lab-policy,lab-runtime,lab-resources}/` 各自真实 binary +
   Dockerfile（非 root 65532、只读根兼容）；`contexts/lab-portal/` 使用已验证 HTML +
   审查过的 nginx.conf（8080、/tmp 临时路径、USER 101）。manifest 记录
   buildContext/dockerfile/buildCommand；镜像仍未构建，digest 为 null。
3. **身份 JSON 交付**：`deploy/portal-identity.yaml`（ConfigMap
   `lab-portal-candidate/lab-portal-identity`，键 `identity-config.json`）与
   `deploy/portal-identity.patch.yaml`（container `portal`，`subPath` 单文件、
   `readOnly: true` 挂到 `/usr/share/nginx/html/identity-config.json`，不覆盖 HTML）。
   公开 JSON 与 `identity-export/logout-config.json` 完全一致。
4. **可重建入口**：`deploy/platform/release/package-release.py`（提交到源码树，包内
   `tools/package-release.py` 可追溯副本）：显式 source/frozen ref、artifacts、output；
   拒绝已存在输出；校验产品 tree 与冻结一致；生成 manifest/SHA256SUMS 并复核。
   README 写明准确命令与联合管理员步骤（bootstrap→OIDC-only→RO→UUID/registry/Home
   零额度→CPU→单 T4；A/C 共用同一 serving TLS；Secret/镜像/真实身份未知即 blocked）。

## Blocked（准确最后步骤）

- 镜像 build/import：无用户态 builder；按 `contexts/*/Dockerfile` 在联合窗口构建、导入并
  回填真实 digest（不得用二进制 SHA 冒充）。
- Keycloak 官方 tag/digest：只有现网 imageID，未核验来源。
- quota-helper C 静态编译：无 cc/zig，源码在包内。
- 真实 UUID/UID/project、Secret、CA/DNS、镜像摘要仍待联合输入；未伪造 READY/额度。
