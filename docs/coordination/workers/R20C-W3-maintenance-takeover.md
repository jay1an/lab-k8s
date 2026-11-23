# R20C：现有 W3 接手维护执行链路，W5 随后复验

你是原 W3。只用现有 `/home/jay1an/coder/worktrees/w3-round6-joint`，不新 worker/分支/工作树。此次 W1 暂停维护脚本提交，W5 保持独立验收；不改 Runtime/模板/Policy/前端。中央最新说明优先于你工作树中的旧轮次记录。

## 背景与输入

- 用户要把两计算节点独立 `/data` SSD 做个人盘，支持同一用户多个工作区跨节点挂载。当前只准备主机配额/NFS 工具，个人盘登记/导出/PV/PVC 接线是后续阶段。
- 三节点已由用户 sudo 只读采集：中央 `/home/jay1an/coder/development/docs/coordination/evidence/R19/field-observations-20261123.json`。t4-01 `.213` 与 t4-02 `.110` 均 `/data=/dev/sdb1` ext4，各 du 20480B；UUID 分别 `e69ede81-81a1-4cd4-84e8-53b8fd58148c`、`c3e7aa37-0c6a-4b76-85f3-e8c98eb691c6`。control `.179` 的 `/data=/dev/sda1`、UUID `885c6f80-ad07-4926-a066-46a997e380d8`，余量 813288386560B，已有 Home/NFS/数据库，不能卸载/停改；新增备份候选 `/data/lab-storage-maintenance` 尚不存在。
- W5 报告 `/home/jay1an/coder/development/docs/reports/W5-R20B.md` 列 1–9；原 W1 `946bc1a`，源码 `/home/jay1an/coder/worktrees/w1-platform-storage/deploy/storage/ssd/`。现包 `/home/jay1an/coder/target/ssd-maintenance-r20b/bundle-r20b-20261123` **禁用，不执行**。
- 缓存 helper `/home/jay1an/coder/target-r10/build-20261116T155227Z/compiled-storage/quota-helper`，源码 W1 `scripts/storage/quota-helper.c`。已通过的其它主机逻辑可只读复用；不要合入 W1 全树或再复制旧 plans。

## 交付目标

在自己的 `deploy/ssd-maintenance/` 形成一个足够小、能实际运行的阶段入口；README、两节点计划与打包都使用同一入口/来源。交新独立包，不覆盖旧包。

1. **第一优先：默认无动作。** 没有 `--execute` 时只输出计划并返回，任何阶段均不调用真实外部命令、不写文件；模拟与实际执行明确分开。任何未知 rc/超时/字段损坏受控失败，不能 traceback 或向后继续。
2. 真实计算节点变更在该节点本地执行。每次写阶段前核验**实际 hostname、/data 独立挂载、source/fstype/登记 UUID**，防止传 `--node` 就能改另一台机器，尤其不能卸载 control 的 `/data`。只允许这两块数据盘，保系统盘。helper/tools 安装在 prepare，verify 仅核验。
3. consumers found/unknown 均不允许卸载，诊断工具的 `safe_to_stop` 也须 false；批准清单后仍要复检 none，不能靠审批参数跳过。脚本用自身目录定位，任意 cwd 运行都有效。无自动 kill/停工作区。
4. **真实备份必须产生文件并验证。** 不把二进制 tar 当文本 capture 后丢弃；不能靠 tar 列表里出现 `BACKUP_VERIFIED` 字符串或手填 verified=true 冒充。给出适配用户交互 SSH/sudo 的两端实际操作和验证入口，不假定跨 SSH 会话复用 sudo 缓存，不改全局 sudoers。现数据极小，可考虑有严格容量上限的 tmpfs 临时归档再 scp 到 control，明确路径/权限/容量限制；禁止系统盘大文件暂存。最终一致备份在停写后进行，保数字属主/ACL/xattr，实际核对传输完整性与元数据；失败/缺失禁止卸载。验证机制必须由真实校验代码产生并与本节点/本次源/目标绑定。
5. fstab 只对实际登记 UUID 的唯一 `/data` 行生成候选/diff/备份和受批准的写入/回退步骤，其它行保持；畸形/重复/错 UUID 行受控拒绝。没有批准不写 `/etc/fstab`。e2fsck 0/1 才可按流程继续，含 2 暂停等人工处理，其它错误/超时均停，不自动重启或读写挂回异常盘。
6. 盘点所需软件包的已安装状态与实际 `.deb` 缓存：control 最小 ACL/传输需求，compute ACL/psmisc/quota/nfs-kernel-server；缺项列包/版本/架构与模拟安装下载体积（未能取得就注明未知），国内源优先、总 5MB/s，**本轮不下载/安装**。不得说 apt-cache policy 就是缓存。安装的服务启动影响列清，control 旧 Home/NFS/DB 保留。
7. quota 核验按 helper 实际 schema 和进程 rc 读取 accounting/enforcement，不能把 exit 0 或特性列表当成功。当前 helper 源码确实只返回这两键（W5 #9 为稳健性建议，并非已证实的当前 schema 不兼容），可按字段判断。主机配额能力验收不要求尚未配置的 `/etc/lab-ssd/config.json` 或完整平台预检事先通过；全球/用户空间 Ready 留后续，不伪造。

## 自测与验收

W1 旧 selftest 仅给模拟器喂成功结果，无法证明真实命令可用。此次需证明实际入口和最终包一致：

- 在进程/命令拦截下，对每个阶段**不带 execute、不带 simulate**调用，断言零外部调用、零写入；不是只测模拟分支。
- 真实入口的 `--execute` 仅在命令替身中跑；错主机/错盘、found/unknown、备份缺失/损坏/源命令失败、畸形 fstab、e2fsck 2/3/4/8/超时均无后续危险动作。正确场景应调用真实实现路径，不能伪造验证字符串。
- 只在自有临时文件做一次真实归档/传输替身/验证正反例；保留模式/链接/可测试的 xattr，实际 ACL/root 异属主能力未测就留现场，不假称通过。
- 从最终包根和另一个 cwd 各运行实际诊断/计划入口；生成器直接消费已给的 observations 列表，两个新 plans 均对应本入口，不含旧流式 sudo 命令、安装步骤不出现在 verify。
- 自测每项必须断言预期，失败使自测非零，不能只打印失败列表后 exit 0。

先自行通过，再交 `docs/reports/W3-R20C.md`（附新包/源码提交/可复现命令）。**W3 先做 → 完成后用户再转原 W5 复验**，W5 写独立 `docs/reports/W5-R20C.md`，只验上述执行链路；W1/W2/W4 暂停，不重跑旧业务/整包 SHA。

全部仅本机临时文件/模拟命令，无 sudo/SSH/kubectl、无真实盘/数据/服务/备份写入、无安装下载。用户提交只读结果尚不包含维护写入批准；包审过后由统筹给用户确认具体范围及终端命令。
