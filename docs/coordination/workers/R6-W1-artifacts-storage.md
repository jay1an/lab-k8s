# W1：可重建产物、数据库与存储保全

先读 `/home/jay1an/coder/development/docs/coordination/workers/ROUND6.md` 和候选准备报告，从 **`coordination-round6-v1`** 在独立`worker/w1-round6`工作。沿用旧worker，不新增代理；统筹只指导和验收。范围仅 `deploy/platform/`、新增`deploy/candidate-artifacts/`、必要`services/lab-storage/`及`docs/reports/W1-R6.md`。

目标：交付能重建、校验、恢复的官方Coder/Lab候选输入与联合操作包，不能继续以旧定制二进制、emptyDir手工补文件或未构建digest称发布就绪。

1. 先盘点`/home/jay1an/coder/snapshot-2026-11-13/assets/`、`releases/`及现有工具，仅读取必要目录/manifest/哈希。区分固定官方Coder v2.38.7与`+lab.local.password`定制版，原始包和恢复包分开；不重复拉镜像、不升级版本、不删旧资产。核对Linux amd64，官方来源/原始digest与文件SHA有证据。
2. 用同一source ref构建Lab Policy/helper、Runtime、Resources及Storage执行器所需用户态产物，列出依赖/启动路径；可复用已通过构建，不修改其他owner源码。给W3明确helper的绝对路径/调用依赖，不能只打包到用户工作区。所有产物写忽略目录或新独立输出目录，不提交ELF/镜像/依赖缓存。
3. 修订runtime pack中旧定制版输入说明，保留恢复用途但候选必须拒绝拿定制Coder冒充官方。审查`build-pack.py`当前将provider文件普遍chmod0644的问题，保持实际可执行文件的权限；用产物目录真实跑离线terraform init/固定providers和helper --help等无网络/无集群检查。SHA/架构/可执行位/缺文件等校验有实际拒绝证据。
4. 有用户态OCI组装工具可用时可离线构建/校验OCI产物；否则交完整Dockerfile/context/步骤，明确未构建，不伪造image digest。禁止docker/containerd宿主socket、ctr导入、推送或节点镜像安装。镜像标记digest与文件SHA分别记录，W3/W4消费同一清单。
5. 重新核对Postgres持久化候选：现网仍emptyDir、无StorageClass、现有`lab-portal`已经在用，必须保留旧Pod/目录/所有PVC；不靠删除旧Pod备份自身。生产固定PG18.6镜像来自既有digest，用户态PG16只用于当前单测，不得顺带把现网降级/迁移成16。准备独立库/角色、Retain卷、最新备份、校验与恢复步骤；只用合成数据可做用户态复演，真实备份/Secret/现场恢复列联合步骤。
6. 临时NFS与个人Home：候选使用受控新测试身份/新路径，先盘点实际UID/GID注册表与范围的步骤，不能猜测/重用另一套平台身份或改旧目录权限。准备硬配额、PVC保留、只读公共卷、越限/重建/回滚验收；NAS未到货不声明其性能/迁移已通过，Scratch保持关闭。

交`artifact-inventory`（路径/来源/架构/版本/文件hash/OCI digest或未构建状态）、打包/验证入口、存储/DB联合操作包、`W1-R6.md`。包默认只渲染/验证，不创建系统路径、不apply、不恢复现网；回滚不得删Home/PVC/数据库或关闭gate。若需要W2的真实ID校验字段、W3的候选镜像/路径参数，先交具体输入输出，再在统筹共同ref完成接线。
