# 原W1：交接修订后直接构建CUDA候选

继续原worktree/分支，当前76c25d2。CPU r15k镜像本体此前已验收，不重下、不覆盖、不重做双UID全版本smoke。

先读中央 `docs/reports/COORDINATOR-R15P-REVIEW.md`。本轮driver=580.178.04、两节点各2T4、每卡15360MiB的事实已齐；不是等待用户确认的状态。CUDA只有方案尚未达到原“候选构建”的交付。

## 先交小修，不等下载

1. `node-import.sh`同时把ARCHIVE改为r15j、REF改为993d1311…会exit0，证明没有锁定本批2bfaec20…/a72…。固定本次允许ref/repository、manifest和config身份；ARCHIVE路径可改以便拷贝，但REF不能反过来定义“已审核目标”。加成对旧镜像负例；只校验小metadata，不重算1.7GB全SHA。
2. 回读必须核对精确ref和manifest，不能grep到任何lab.local/cpu-dev就算完成。拒绝未知参数；--execute前不调用ctr，失败不清缓存/不重启Pod。导入仍由用户root终端执行，你不执行。
3. `HANDOFF.json`的“keep entrypoint; do not override”要更正：现已通过的Coder模板是tini→/tmp CA/NSS→coder_agent.init_script，合法覆盖基础镜像入口；lab-workspace并非通用Coder入口。不要让W3删除这一链，也不要为文档修订重建CPU镜像。路径样例写实际工具路径和模板要求，明确ctr未实跑。

## CUDA继续做到实际产物，不再停在检查清单

4. 统筹已查官方资料：CUDA12.8 Update1的Linux驱动表下限570.124.06，用户580.178.04满足；PyTorch官方有2.7.1 cu128组合，T4能力7.5。可继续你提出的12.8.1-devel-ubuntu24.04 + torch2.7.1 cu128候选；固定实际linux/amd64 manifest及Python/wheel版本，核对后按已有授权下载并普通用户构建。不等GPU后端，不升级宿主驱动。
5. 官方链接见中央复核报告。实际wheel的sm_75覆盖仍需检查；CPU-only机器torch.cuda.get_arch_list可能因为无GPU返回[]，不能误判不支持。本机用静态fatbin/编译目标和工具/torch导入smoke；真正设备验证留用户/统筹。
6. 沿用非root、只读根、可写Home/tmp、CA/NSS/可信workspace ID和凭据不入镜像原则。新CUDA产物新目录，现有cpu-dev不覆盖；镜像更新不热改已有Pod。交真实OCI/配方/启动结果与未测项，不只交candidates.json。
7. 若网络失败，记录实际错误、已完成层和可续接位置；不得虚写仍缺driver。代理10.0.0.180:7890，总<=5,000,000 B/s，唯一队列+中央绝对image-download.lock，所有层/子安装器一起限速；无保障不并发拉层。优先缓存。

交 `docs/reports/W1-R15Q.md`；交接小修先给即可。无root/kubectl/节点SSH/真实库/Secret/Home/导入/网关写；不新增worker或自动消息。
