# 原W2，C1：带实际工作区的旧账号身份迁移

384ab9f已复验，真实数据保持成立；当前按[C1精修](R6E-W2-C1-FIXES.md)只关闭
离线顺序/完整绑定证据/新脚本清理三组问题，本页保留为原C1要求，不扩到C2。

继续现分支`worker/w2-round6-auth-evidence`，当前`78433ea`；保全工作树，不新worker/分支。
A(E1/E6)、B来源/跳转/Cookie均已验收，先读统筹`docs/reports/COORDINATOR-R6E-B.md`最新记录。
本次只补原E5/E4中的**有数据身份迁移**；C2剩余写权限对照留下一批，不返工A/B或部署产品。
统筹只指导/合成/验收，实现由你完成；不改上游Coder或冻结v1.1/v1.2接口。

## C1.1 在迁移前先有真实数据

用自己的官方Coder/Keycloak/随机Coder与Policy库，准备旧成员A和对照成员B、独立管理账号。
先让A有实际template/version、workspace、成功build和非空rich parameters（如cpu=4），
B也有自己的workspace/参数。模板只用现成coder_parameter + terraform_data，无Agent/K8s/
hostPath/local-exec/外部资源。不能仅插入假的Coder workspace行或用空列表200作正例。

迁移前就在Policy库建立A/B的subject、READY Home和与实际workspace/build/template ID关联的
workspace_bindings；至少一条非空binding。应用现有完整migrations，不新设计表/契约。
namespace/home_claim/volume_name按现有契约准备合成值，明确这是绑定元数据fixture，
没有创建Kubernetes/NFS资源。不能等转换完才插入Home，再声称保留了迁移前绑定。
记录baseline：A/B UUID、workspace ID/owner/template/version、build ID/参数、subject ID、
Home UID/GID/project/volume/hard_limit及binding关键字段/关联ID；snapshot留私有目录。

## C1.2 离线模拟旧空email，再做一次性元数据映射

先确认无进行中job，停止自己Coder并wait；仅在这个随机测试库移除users_email_not_empty
以构造旧email=''行。旧五位密码hash只作合成legacy fixture；映射前后比较不变，
不得把直接写密码表变成日常注册/改密方案。官方新版本不支持空email，不声称曾用它登录。

映射到管理员控制的保留域标识，建议从不可变UUID生成，避免依赖可改username和大小写。
只更新目标A的email元数据，恢复并验证官方约束，再用同一库重启官方Coder。
用正确新email和旧五位密码实际登录，确认仍是原A UUID，原workspace/build/参数可读。
至少测一次占用标识/大小写冲突被拒，事务回滚后A/B数据无半更新；仅使用自己的合成数据。
给快照、唯一性校验、所需权限和失败回滚步骤；区分email映射与后续OIDC转换的回滚边界，
不能声称完成OIDC转换后只改回email就能恢复所有凭据。

## C1.3 通过官方转换并重新登录同一账号

自己的Keycloak给A配置稳定sub、管理员控制的内部email和可信verified claim。
使用旧密码会话发起官方convert-login，以oidc_merge_state完成转换；
查实际Coder users.login_type=oidc，抛弃旧会话，用全新CookieJar实际OIDC登录确认原UUID。
候选阶段ALLOW_SIGNUPS=false，不新建同名Coder账号，不拿旧Cookie残留当转换成功。
转换可能使旧凭据失效，密码hash也可能按官方语义变化；只要求身份/数据保持，不强求旧会话保留。

## C1.4 对比整条关联链，并检查B未受影响

用A的新OIDC会话GET同一个迁移前workspace、build、parameters，逐字段核对非空数据、owner、
template关联和UUID。Policy中已有subject/Home/binding对应同一个不可变账号与workspace，
UID/GID/project/volume/home_claim等不变，不删除重建这些行或改成新ID来凑通过。
B用自己的会话仍可读自己的workspace/参数，B Home/binding与baseline一致。
至少断言没有新增替身A账号/重复subject；日志不打印密码/hash/token/Cookie/code/state。

## 工具、范围与交付

可复用现有auth5_oidc.py及auth5_workspace.py的可信协议/模板流程，按需抽取共享测试helper；
新增请求仍走B批checked opener和精确origin注册，不复活base.OPENER的plain旁路。
允许在测试启动helper中显式选择1个内置Terraform provisioner，默认0行为保持；
自己的子进程PATH加`/home/jay1an/coder/toolchain/bin`，使用独立TF_CLI_CONFIG_FILE。
Terraform1.17.1；coder2.20.0镜像在`/tmp/tf-mirror`和
`/home/jay1an/coder/toolchain/provider-mirror`，filesystem_mirror已实际跑通，不等外部模板。
Keycloak/JDK位于`/home/jay1an/coder/development/target/review-round6-joint/auth5-inputs/unpacked/`；
固定官方Coder位于`/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder`。
测试PG16为127.0.0.1:55432、用户labpolicy，仅自己的随机库。保留A批私有输出/配置/回收。

交源码/有效测试及`docs/reports/W2-R6E-C1.md`，更新AUTH5-EVALUATION当前结论，给准确
source_ref、完整重跑命令、baseline/after对照、冲突回滚与实际通过/失败项。生成环境不入Git。
若某阶段失败，给HTTP/job状态及有限脱敏错误；不能把静态Home或新建同名账号算有数据迁移。
这是随机库中的数据/关联证明，不证明真实NAS文件、NFS硬配额、PTY/IDE或生产迁移已经通过。
不重跑无关Go/Portal/workspace全套；新C1及受影响共享helper的必要回归通过即可。
root、集群写/server dry-run、真实库/账号/已有Keycloak、宿主socket/NFS/配额、网关/DNS/TLS、
镜像导入/部署切流不做；4190和旧平台保留。
