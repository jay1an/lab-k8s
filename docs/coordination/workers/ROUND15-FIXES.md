# R15验收收口：原四worker继续，不新增

先合入中央 `coordination-round15-review-v1`，保留自己的改动；读中央最新AGENTS、`docs/reports/COORDINATOR-R15.md`和本人文件。这里只修已复现问题和上轮明确尚未完成的功能，不重做Home/身份/整包SHA，不另开分支或新worker。

## 发送顺序：四份现在可以同步发送，内部有阶段依赖

- W1立即做离线cpu-dev构建；不等其他人。
- W2立即修幂等/发布核验，优先交可执行的GPU/环境版本增量契约和样例；不必等W1完成镜像。真实构建/发布验证留产物齐备后联合执行。
- W3立即修Go Webhook UPDATE并单独提交，catalog例子等独立问题也可先做。型号/环境版本的跨服务接线等待W2契约，拿到契约即可继续，不必等W2全量实现。
- W4立即修说明丢失/必填一致/误报待接入及统一客户端、准备页面。型号申请/审核交付等最终接线等待W2契约；完整更新流程还要和W3可执行路径对齐，不自行假定接口。
- W3第一个小修通过后统筹可先用已有缓存镜像继续CPU验证，不以W1新镜像或全部目录功能完成为前提。新环境/型号功能的联合验收等对应W1产物、W2后端、W3接线、W4页面齐备后进行。

| worker | 提示词 | 优先交付 |
| --- | --- | --- |
| W1 | [R15F-W1-executable-image.md](R15F-W1-executable-image.md) | 可实际离线构建/启动的cpu-dev，不再仅文件检查绿灯 |
| W2 | [R15F-W2-functional-backend.md](R15F-W2-functional-backend.md) | 重试幂等与发布核验；先冻结可执行GPU申请/授权wire，再补全实现 |
| W3 | [R15F-W3-runtime-and-catalog.md](R15F-W3-runtime-and-catalog.md) | 先小提交修Go Webhook的UPDATE节点误拒；修实际catalog例子/升级与发布接线 |
| W4 | [R15F-W4-complete-flow.md](R15F-W4-complete-flow.md) | 保留说明/必填一致/移除假待接入，完成审核→发布→交付与型号选择 |

中央真实VAP默认字段5项已通过，不重做这一修复或继续扩写自制CEL解释器。保留中央新增功能回归；旧例子/文件--version/编译通过不替代实际功能。W2先交增量契约给W3/W4，不能再次只有GpuSelection schema而没有请求/Grant/binding/decision路径。W3第一个小修不等待整个GPU功能完成。

实际CPU/镜像导入/Registry/NFS/集群与库写仍由统筹联合执行。下载仍只有W1统一锁/代理合计5MB/s，现有大底座/Node/provider均可本地复用。不要修改现网已READY的Home、角色或预算；本轮待修新代码还没有上线。
