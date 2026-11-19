# R15S验收：CUDA本机接受，W2外部占用写入回归待修

2026-11-19（新加坡）。用户确认W5已结束，已读其在W5-R15R.md中的最后追加；文件名不是判断轮次的依据。本轮不重跑大归档SHA，不执行root/真实集群/库/镜像导入或下载。

## W1 ea6331f

新CUDA/PyTorch基础候选已实际构建：`target-r15s/cuda-dev.oci.tar`约12.3GB，Python3.13.18/torch2.7.1+cu128，nvcc12.8.93。W5两个真实结果JSON与日志均已读取：UID10000/10001、private user/net ns、readonly_root=true、final_exit=0，nvcc编译sm_75、torch/numpy导入及378条sm_75 ELF证据成立。只接受工具/静态架构范围，不称真实T4、K8s挂载、Agent/IDE/NSS/Registry/节点导入已通过。原制品保留，不因新SSD任务重下或覆盖。

## W2 30c7fae / fcd7874

原同build HTTP冻结响应修复，中央真实Handler→随机PG通过：修改目录后仍返回原Tesla-T4/15GiB，binding不变。

**外部占用原子修复遗漏了成功路径赋值/写入。** 当前refreshGPUType接收externalIn用于相同观测的比较，但计算available仍读取旧external_occupied，最终UPDATE不写external_occupied。删掉事务外UPDATE后，新观测的外部占用完全丢失。

中央本轮只跑受影响5个目标（独立归档源码、随机回环PG finally DROP）：

| 目标 | 实际结果 |
| --- | --- |
| 同型号2卡，外部占1，available应1 | FAIL，仍2 |
| 2卡-外部Pod1-无Pod RESERVED1应0 | FAIL，仍1 |
| 新正例：成功刷新后external应1/available应1 | FAIL，external0/available2 |
| 旧source拒绝不修改external | PASS，但before=after=0，无法证明成功路径正确 |
| 实际HTTP同build返回冻结GPU | PASS |

新正例 [fixture](../../scripts/review/fixtures/r15s-external-positive_test.go.txt)，与原r15q helper fixture配套。日志 `target/review-r15s/focused.log`。这是一处遗漏导致的3个失败，不重开已过7项设计；W2先在同一库存事务应用externalIn并写回，再交SSD新契约。现网未部署本批，GPU仍关闭。

## 当前与下一轮

W5的CUDA最终补充接受；没有看到其针对fcd7874成功刷新路径的新证据，不把较早406fed8的7绿代替当前源码。让原W5按确切ref复验这一处即可，旧认证/Home/Jupyter/前端全量不返工。

用户已授权开始新SSD工作、可选NAS同步和时间展示、暂不用Scratch。依 [R16发送顺序](../coordination/workers/ROUND16-SSD.md)：现在W1/W2/W5可同步发，W2先旧回归再契约；W2交契约后W3/W4同时启动。复用原五人，不新增，不自动消息。统筹继续合流与独立终审，新SSD/现有个人文件/root/现场均未改动。
