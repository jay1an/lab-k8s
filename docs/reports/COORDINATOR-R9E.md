# R9E：离线发布封装验收通过

日期：2026-11-16 UTC。原 W1 四个提交已合入中央，产品冻结仍为
`61ebbe46b60e6b4eb915403dc85d5af5382cbe85`。协调定位
`coordination-round9-release-accepted-v1`；不重新派发 R8/R9 修复任务。

## 接受的发布物

目录：`/home/jay1an/coder/target-r9e/release-20261116T141825`，权限 0700。
原 R9/R9F 包及本轮重建证据保留，未原地覆盖。

| 项目 | 值 |
| --- | --- |
| W1 提交 | `668fee2`、`e211b6a`、`a7c3775`、报告 `0fae607` |
| 中央对应提交 | `3965517`、`94a8201`、`94a1fc3`、`a24b2d7` |
| 制品 build ref | `4bc09d3442b6d44f006142c0e18d56df3d5f8f98` |
| 封装 ref | `a7c3775a34de8c8020241801823a9848797ace33` |
| 制品与冻结产品原始全树 | `0887cc909310bce34deb9c659f063e483815341b` |
| manifest SHA256 | `274d11f0163f2a25eeb341cfd206d50c6123762b7f2c1f8b743e0c235a75f99c` |
| SHA256SUMS 文件 SHA256 | `2c13e82a9b48024ac632e65c6efe2987906730d4d38a3fcf5c22763dcc4dd738` |

## 中央独立复验

| 实际执行 | 结果 | 证据（中央 checkout 下） |
| --- | --- | --- |
| 发布包验证 | **12 passed / 0 failed**；123 个 payload 完整校验 | `target/review-round9/release-bf108705/review.json` |
| 包内打包器实际重建、README 校验命令、发货 Nginx HTTP 请求 | **9 passed / 0 failed** | `target/review-round9f/execution-ffbeba5a/review.json` |
| 新生成的包再跑相同发布验证 | **12 passed / 0 failed**，计入上行重建判据 | `target/review-round9/release-65b6a627/review.json` |

四个真实 amd64 可执行文件、runtime-pack 与三 provider 真正离线安装、正式 HTML 来源、
公开退出 JSON、存储工具在包外 cwd 的自包含运行、四镜像上下文、公开 ConfigMap 单文件
只读挂载均通过。打包器完整保留 manifest；README 采用有效的标准校验命令。

发货 Nginx 配置与冻结 Git、HTML 元数据三个 SHA 完全相同（`1201c23d…`）。实际请求
首页、JS、公开 JSON 均得到精确内容；缺失资源 404；health 独立返回 ok。测试使用现有
用户态 Nginx 1.24.0，仅替换临时路径与监听端口；**最终 1.27 镜像尚未运行**。

此前的三类执行错误已关闭。这是离线封装通过，不是镜像、硬配额或真实集群上线通过。

## 操作约束与报告勘误

W1 报告中“校验输入 SHA”需要收窄：当前打包器检查产品 tree、Nginx 来源与输出 SHA，
但没有自动执行输入包的 `SHA256SUMS` 校验；它要求调用方提供已验证制品。本轮统筹已在
原 R9 输入目录执行 `sha256sum --check --status SHA256SUMS`，exit 0。后续每次重建前都
必须先独立校验输入，失败不得调用打包器。无需因此改动已经通过的业务产品。

README 的镜像命令实际覆盖 build，没有给出可执行的导入命令。导入尚未授权，下一阶段
先构建本地归档；准确操作与范围见 [联合构建计划](../coordination/JOINT-BUILD-R10.md)。
不把“README 有步骤名称”当作导入、bootstrap 或部署已验证。

## 现场只读刷新与准备

移除查询子进程的 HTTP/HTTPS/ALL 代理后，五项查询 exit 0（未改全局代理或 kubeconfig）。
3 节点 Ready，两计算节点各 2 张 GPU allocatable；候选 7 个命名空间均未创建；旧平台
11 控制器副本仍为 0，9 PV 与 9 PVC Bound。证据
`target/review-round9e/preflight-direct-afbb3a18/review.json`。
此前继承代理的查询超时，空数组不能作为零资源证据，已用本次成功查询替代。

宿主为 Ubuntu 24.04 amd64；缺 Buildah、GCC，现有 libc6-dev 与 runc 可复用。
只读安装模拟：`apt-get -s --no-install-recommends --no-upgrade install buildah gcc`
exit 0，**36 个新包、0 升级、0 删除**，实际安装未执行。

官方 registry 元数据只读查询已取得 Keycloak 26.8.2 与 Nginx 1.27-alpine 的 index 和
linux/amd64 manifest 摘要，见联合计划及
`target/review-round9e/registry-448d475c/review.json`。只查询 manifest，没有拉取镜像层，
没有验证签名、导入或生产运行。

## 下一步

W1 本轮关闭，W2/W3/W4 继续暂停，不新增 worker。下一步由用户和统筹进入范围明确的
联合构建窗口，先安装工具、编译辅助程序和构建四个镜像归档，再审查下一阶段部署输入。

本轮未执行 root、系统安装、集群写（含 server dry-run）、真实库/账号/Secret、NFS/配额、
镜像构建/导入/推送或 DNS/TLS/Caddy 变更。旧卷/数据/备份/源码保留，过期演示不恢复。
