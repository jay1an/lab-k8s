# R15验收收口：原四worker继续，不新增

先合入中央 `coordination-round15-review-v1`，保留自己的改动；读中央最新AGENTS、`docs/reports/COORDINATOR-R15.md`和本人文件。这里只修已复现问题和上轮明确尚未完成的功能，不重做Home/身份/整包SHA，不另开分支或新worker。

| worker | 提示词 | 优先交付 |
| --- | --- | --- |
| W1 | [R15F-W1-executable-image.md](R15F-W1-executable-image.md) | 可实际离线构建/启动的cpu-dev，不再仅文件检查绿灯 |
| W2 | [R15F-W2-functional-backend.md](R15F-W2-functional-backend.md) | 重试幂等与发布核验；先冻结可执行GPU申请/授权wire，再补全实现 |
| W3 | [R15F-W3-runtime-and-catalog.md](R15F-W3-runtime-and-catalog.md) | 先小提交修Go Webhook的UPDATE节点误拒；修实际catalog例子/升级与发布接线 |
| W4 | [R15F-W4-complete-flow.md](R15F-W4-complete-flow.md) | 保留说明/必填一致/移除假待接入，完成审核→发布→交付与型号选择 |

中央真实VAP默认字段5项已通过，不重做这一修复或继续扩写自制CEL解释器。保留中央新增功能回归；旧例子/文件--version/编译通过不替代实际功能。W2先交增量契约给W3/W4，不能再次只有GpuSelection schema而没有请求/Grant/binding/decision路径。W3第一个小修不等待整个GPU功能完成。

实际CPU/镜像导入/Registry/NFS/集群与库写仍由统筹联合执行。下载仍只有W1统一锁/代理合计5MB/s，现有大底座/Node/provider均可本地复用。不要修改现网已READY的Home、角色或预算；本轮待修新代码还没有上线。
