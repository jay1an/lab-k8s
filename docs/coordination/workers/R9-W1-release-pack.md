# 原 W1：从已验收代码准备最终离线发布包

继续 `/home/jay1an/coder/worktrees/w1-platform-storage`、原分支，不新增worker/分支。
这是发布制品准备，R8代码修订已经关闭。先读中央
`/home/jay1an/coder/development/docs/reports/COORDINATOR-R8B.md`。
冻结基线：**coordination-round8-code-accepted-v1**（用git解析其完整commit，勿手填旧ref）。

你可以安全合入该tag，保留现有工作；不要reset/覆盖源码。构建source_ref如为你实际的
merge/封装提交，必须如实记录，并同时记录frozen_code_ref、相关产品目录的git tree/hash
与冻结版本一致。不能把旧分支或未验证binary贴成冻结commit。默认用当前checkout导出，
不使用W2 exporter的可选--source-root。统筹只合流/验收/指导，你完成封装。

## 交付一个实际目录

在源码checkout之外创建本次专属、不可覆盖的目录，例如
`/home/jay1an/coder/target-r9/release-<short-ref>-<run>`，权限0700。报告给出真实绝对路径。
至少包含以下实物或逐项明确blocked的条目，不能只交README/旧manifest：

1. **发布清单/校验。** source/frozen ref、产品目录tree/hash、工具链/平台linux/amd64、
   输入输出文件SHA256、binary与image状态分开、每个组件的build context/命令/镜像引用。
   生成SHA256SUMS并实际核对；文件哈希不能填入imageDigest字段。维护原子/不可覆盖输出，
   保留全部历史包、源代码、旧卷/备份。
2. **核心服务制品。** 官方Coder v2.38.7、terraform1.17.1、三provider镜像/锁文件、
   lab-policy-helper、lab-policy、lab-runtime、lab-resources、storage executor/配额helper
   的需要部分。先按目录tree/hash盘点旧制品；能证明源码/构建条件相同的复用，不能证明的
   用现有Go1.26.10/工具链按本次源编译。核对ELF amd64和可执行位，记录真正构建参数；
   只运行受影响的版本/配置/打包校验，不重跑已过业务矩阵。禁止+lab定制Coder进入候选。
3. **实际运行包/镜像上下文。** 复用build-pack.py的candidate验证，正式包内helper、
   terraformrc与coder/kubernetes/external provider位置符合现有/opt/lab/runtime约定；
   离线安装正例在本次临时目录做，不改全局缓存/系统配置。为Policy/Runtime/Resources及
   Portal交完整可重建上下文，镜像非root/只读根与部署清单兼容。若需新封装脚本/Dockerfile
   放deploy/platform/release/或本次输出，不改已验收服务Go/权限规则/网页产品代码。
4. **Portal正式制品。** 从干净且与冻结代码一致的实际Git工作树build/package，保持现有
   source_verified/dirty/hash检查，禁止review/identity/fixture包冒充production。公开origin
   固定https://coder-candidate.lab.internal，app wildcard固定*.apps.coder-candidate.lab.internal。
   用W2默认export输出的logout-config.json交接正式 `/lab/identity-config.json`：优先作为
   独立公开ConfigMap只读挂到静态HTML目录，外层release manifest记录其hash；不要向源码
   注入真实凭据，不在打包后偷偷改dist又保留旧hash。若选择其它已支持静态配置方式，必须
   同样可重建/可核验，不能省略完整退出配置。需要部署覆盖时放你的release overlay，
   保留W4的产品/Dockerfile来源校验，不直接修改W4目录来绕过dirty检查。
5. **真实镜像来源与最后步骤。** 先只读盘点本地OCI归档/节点已记录镜像，复用可证明的
   amd64资产；缺官方Keycloak/Postgres/Coder镜像则给准确来源/版本/摘要查询/拉取计划，
   不全量重复拉。自有镜像能在不借用Docker/containerd管理socket的用户态环境构建才做；
   当前PATH未发现常用构建工具，无条件时保持imageDigest=null/blocked，并提供完整上下文、
   待联合执行的准确build/import/核验命令。不要sudo，不访问管理socket、不push/导入/部署，
   不为消除REPLACE编造摘要。此处是有实物的最后构建步骤，不是只说“待operator”。
6. **给统筹的部署输入。** 汇总W1实际PG/卷输出、W2policy/idp/OIDC/public config与必需
   Secret namespace/name/key、W3sources/TLS/现网只读输入与Portal覆盖；生成可审阅文件清单。
   真实UUID/UID/project/CA/DNS/镜像/Secret未知继续blocked，不能插假READY Home或开放额度。
   Token私有来源/初始化/投影步骤与阶段明确，初始compute0，A/C共享同一次serving TLS。
   说明从私有bootstrap到OIDC-only/精确RO token的步骤，不能把未取得的凭据当既有。

原W2/W3/W4不用重派。遇到确实需修改已验收产品源码的具体问题，先给统筹文件/原因/最小
建议，不顺手改上游/鉴权/额度或重新开旧修复整轮。封装新增实现归你负责，可本机验证。

## 验收与权限

交 `docs/reports/W1-R9.md`、实现提交、实际目录/文件列表/校验结果、复用与重建理由，最后
单独列出准确的联合管理员步骤和当前blocked输入。不要提交大二进制/镜像包/Secret或私钥。
构建任务结束后由用户通知统筹，不自动发其它会话消息。

依旧无root/sudo、系统服务改动、任何集群写/server dry-run、真实账号/库初始化、NFS/
硬配额/mount/chown、镜像导入/push、DNS/正式证书/网关变更授权。只准备本机不可覆盖包和
非特权只读盘点；旧部署/4190不恢复，旧数据/备份保留，当前4320与原TTL不改。
