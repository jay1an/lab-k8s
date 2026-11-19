# R15R：并行继续，保留已通过的交付

**原W1/W2/W3/W4/W5的五份提示词可以同时发送，不新开worker。** 先读 `docs/reports/COORDINATOR-R15Q-REVIEW.md`。统筹仅指导/验收；现场与root仍留用户联合。

| worker | 立即开始 | 真正依赖 |
| --- | --- | --- |
| [W1](R15R-W1-cuda-resume.md) | 修复中断下载、续接并实际构建CUDA | 无其它worker前置；不重做CPU镜像/导入脚本 |
| [W2](R15R-W2-inventory-helper.md) | 旧CPU绑定兼容、GPU重放、helper输出小提交；库存7例 | 不等W3/W4；先给helper小提交，不必等泵全完 |
| [W3](R15R-W3-gpu-consumer.md) | 按已有gpu JSON做helper→Terraform→PodSpec映射/测试 | 最终helper进程联调等W2小提交；Jupyter任务已接受，不返工 |
| [W4](R15R-W4-form-closure.md) | 混卡拒绝、型号/显存完整展示 | 不等CUDA或GPU现场；沿用已有公共字段 |
| [W5](R15R-W5-consumers.md) | 先复核中央目标fixture，再接小ref复验 | 各部分只等对应提交，不等全员报告 |

Jupyter路径修复与cpu-dev profile已交，官方实例网页由统筹后续独立验收；GPU仍关闭。当前没有需要用户先执行的root/导入操作，不重放旧更新包或完整认证/Home/SHA矩阵。
