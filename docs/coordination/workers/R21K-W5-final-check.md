# 原W5：仅复验两项收尾

W1/W2两个小提交后发，沿用原验收树，读中央ROUND21K-TWO-SMALL-FIXES。R21J已过功能按原结论接受，不重复全矩阵。

1. 真实HTTP覆盖POST backup、GET列表items/active/latest及GET/PUT settings内嵌任务，确认无内部lease/worker/attempt/claim/volume字段，包括RUNNING非空值；内部claim/report仍有合法fencing，W4既有键不变。
2. 对所选Longhorn1.13真实shareManagerNodeSelector规则验证自定义SC值lab.example/role:compute，两个compute标签匹配、management不匹配；不是仅有compute字符串/Longhorn tag。镜像归档沿用上轮，不重下载/散列。

短报W5-R21K，明确两项通过与真实安装待验，无root/SSH/现场写/Secret/新下载。若另有事实性问题给最小触发，避免扩旧矩阵。
