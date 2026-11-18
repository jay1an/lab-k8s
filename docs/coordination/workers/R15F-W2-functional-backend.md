# 原W2继续：重试/发布验证和完整型号授权链

继续原分支/工作树，先合中央review tag，读 `COORDINATOR-R15.md`。只改Policy与R15增量契约/样例/报告，先把更新后的可执行契约交W3/W4。不要再以W1真实GPU/新镜像未到为由跳过本机型号授权实现；当前T4样例已在中央，可用合成多型号做本机否定测试。

中央两个真实HTTP+随机PG回归均失败：`internal/httpapi/coordinator_r15_review_test.go`。

1. 相同身份/Idempotency-Key/body两次POST image-requests产生不同request_id。当前handler/store完全忽略key，契约却写所有写操作支持。复用既有幂等机制覆盖这些增量写入，相同请求回放不重复建单/重复审核，异内容同key按既有规则冲突。不要删中央测试或把重复提交解释成新申请。
2. image_ref像digest且两段任意字符串证据、两个随机不存在的Coder UUID，就能publish 200。发布必须核验官方template/version存在且相互关联、受控镜像与版本一致，并和实际构建/验证来源对齐；不能只检查UUID指针/字符串非空。只读Coder凭据用于读取，不能授予写权限。模拟正例应提供真实接口形状/关联，负例覆盖不存在/错template/错image/已撤销版本。

目录状态也要真正接入启动门：revoked不能被旧静态catalog继续启动，deprecated按设计允许既有实例重启但不用于新建；只在SQL改status不算生效。与W3协作固定模板版本/环境版本，而不是让用户提供image_ref做授权。修正published→deprecated之后仍可紧急revoked的状态转换（当前WHERE status='published'挡住）；记录必要理由，保留历史/现有运行Pod与Home。

按 `GPU-TYPES-R15.md` 补完上轮明确未完成的类型维度。先交有真实路由/请求/Grant/binding/decision的R15契约，再做store/HTTP/原子预留。`GpuSelection{type_id,count}`不能仅留schema；旧v1.1请求不悄悄接受后忽略。普通成员申请具体型号/显存/整卡，审批限定同类型/数量；保留总预算，不能把3090授权兑换4090/A100，不因CUDA镜像给GPU。

具体已知缺口：params.Spec仍全记GPUStandard、实际Constraints.GPUModels仍为空、旧Grant/ledger不含型号。补可信模板/官方参数来源和有效类型约束，且在总GPU与每类型授权约束下原子预留。库存未知保持未知，缺硬件/授权/容量明确拒绝或可重试，不默默换型号/假排队。现有T4目录memory_bytes=16Gi而W1 metadata实测为15Gi，需要区分标称SKU与实际可见显存并统一契约，不能各写一个值。

给W3明确wire：binding与decision包含哪种已批准GPU类型、对应受控产品label、数量和镜像/模板版本；缺可信类型约束拒绝GPU但不影响CPU。W3负责消费，不要越权改Runtime。W4获得可实现的选择/审批/交付版本接口，不再只有目录；字段完整包含用户说明（如新加notes请同步契约，或明确合并purpose）。

用 `LAB_POLICY_TEST_DSN`（不是DATABASE_URL）运行真实随机库/自建schema集成并确保不是skip：原2项、中央2项、3090→4090/A100拒绝/A100规格区分/并发预留/未知容量，以及旧Home预算目标检查。自己只建合成库，清理自己资源；不真实集群/库/Secret写，不重seed用户数据。报告 `W2-R15F.md`，明确类型链各段实现和交接。
