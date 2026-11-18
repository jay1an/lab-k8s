# 给原W2：环境目录、镜像需求申请和管理员人工发布后端

继续原分支/工作树，不新增worker。先读中央AGENTS和 `/home/jay1an/coder/development/docs/coordination/IMAGE-ENVIRONMENTS-R15.md`。R14L两Home已READY，预算不重seed，原只读Coder凭据已续期，不重做身份/旧矩阵/存储任务。

负责 `services/lab-policy/` 的增量、`contracts/R15-ENVIRONMENTS.openapi.yaml` 及其样例、`docs/reports/W2-R15.md`。不改Runtime、主模板、镜像配方、前端。先独立提交契约与样例，供W4按文件同步，再交实现。

**转发前新增型号需求**：同读中央 `docs/coordination/GPU-TYPES-R15.md`。本轮增量契约还要覆盖真实GPU类型目录、型号+显存+整卡申请/审批、可信Grant/binding/decision，先冻结给W3/W4。保留旧接口兼容，总预算保持，standard/premium只作分类，不让3090的授权兑换成4090/A100。现有 `params.Spec` 将所有gpu_count计GPUStandard、实际Decision未设置GPUModels是具体缺口；修正并增加跨型号拒绝、规格区分/未知库存/并发预留的目标测试。不要以用户自报型号或镜像有CUDA作为授权；GPUModels空不能表示所有型号都允许。当前真实只有T4，其余合成。W3先修CPU CEL不等待此项。

按统筹设计新增环境系列/不可变环境版本/镜像需求表和追加迁移，不能修改旧迁移或清库。支持列目录、用户仅本人申请/取消、管理员审核/人工进展、登记draft版本、验证后人工发布/弃用/撤销。请求approve不等于已经有镜像，available必须关联实际published的交付版本；不启动自动构建/下载或执行用户Dockerfile/RUN/外部URL，不给服务新增宿主权限。

字段包括用途、需要的包与版本、基础环境、GPU/nvcc需求、参考链接（只存不抓）、审核理由、交付版本与时间。版本记录Python/CUDA/PyTorch/IDE/Agent工具版本、固定OCI引用、构建/验证证据、关联官方Coder template/version；published/deprecated/revoked语义遵照设计。旧版本更新使用新行，禁止改已发布版本的image_ref；严禁普通用户修改image/template映射。正式发布若缺真实构建/模板验证输入则blocked，不能用POST一个字符串伪称已经核验。

沿用Cookie/服务角色隔离、CSRF/Origin、Idempotency-Key与既有错误格式、Lab platform_admins角色。普通用户不能读他人请求或draft内部信息，不能通过猜UUID审核/发布；Coder owner不是Lab管理员映射。不要把凭据或任意管理命令返回API。

与W3交接明确版本登记结构和已发布状态条件。第一小批次完成目录/申请/审核/人工状态与可验证的发布输入，不扩展自动CI、任意第三方镜像运行或自动升级训练Pod。对当前遗留模板的兼容/缺版本登记策略明确，不暗中放开未批准版本。内部变更如需扩展decision应增量且不破坏原冻结字段，先写交接由统筹合流。

运行必要随机PG集成测试：普通申请→管理员approve→待构建→发布后available，拒绝/取消、重复幂等、越权/跨用户、已发布版本不可原地改、available没有交付版本拒绝、缺证据发布拒绝，确认旧Home/预算流程保持。仅合成库、本机；清理自己创建的库/进程，不读真实Secret/写集群或真实库。报告明确实现/测试/未部署和给W4的JSON。
