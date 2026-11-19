# 原W5：关闭旧库存，补真正消费者与整链

原1d15486 external修复及旧7例/冻结证据统筹接受，不重跑旧矩阵。R16只是阶段交付，你原报告如实未验端到端，保持这个边界。

**盘点事实增补**：读 `docs/coordination/SSD-COMPUTE-FACTS-R16.md`，用户只允许/data SSD，系统盘排除。随W1小ref补无挂载、错UUID、退回根盘/符号链接逃逸零副作用拒绝目标；用假挂载适配器和自有临时目录，不在真实节点卸载磁盘。配额未知不可Ready；当前可用不等于承诺预算，Calico虚拟速率不当万兆。无需SSH或重做用户已回传的盘点。

1. 先复核中央3目标：`r16-inherited-identity_test.go.txt`继承误拒；`r16-first-sync.test.tsx.txt`无任务首次按钮disabled；`scripts/review/r16-contract-examples.py`验证sync_settings.active_task=null不符合schema（不能只解析YAML）。按W2/W3/W4小提交分别复测，不等全部实现。
2. W2内部小契约→实际Policy进程/随机PG→W1客户端/执行器自有临时文件与受控fake配额适配器→真实claim/report→本人API/管理员API，验证两用户不同容量/同人共享、角色CSRF、不能伪造源路径/目标/UID、无实际报告不能Ready、预算并发、过期回报/重启幂等。不止看路由/结构存在。
3. 同步真复制到自有NAS替身目录再恢复到新目录；单活动任务、成功才更新时间、失败保旧、源文件变化/符号链接越界/NAS满/断连、取消自动不清备份。明确fake配额与真实内核EDQUOT未做的差别。
4. W3真实helper→Terraform→PodSpec→准入，特别是Kubernetes继承的合法形状和覆盖后的身份、跨owner拒绝；W4新交互的首次同步/长任务/管理员/切账号，用真实JSON形状，不只快照展示。
5. 主机事实和真实NFS/网络/EDQUOT统一留统筹联合，本机代码缺失不归因为缺root。按ref给失败与未执行，不编硬件/Ready/成功时间。无root/SSH/kubectl/真实库/Secret/private/用户目录，随机PG最终DROP，不自行下载/新增worker/自动消息。

交 `docs/reports/W5-R16F.md`，边做边交具体小ref结论，不因阶段1报告已发就停止后续约定验证。
