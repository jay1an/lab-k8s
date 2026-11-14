# R6J：保留通过项，补齐实际发布接缝与5位鉴权实测

共同基线`coordination-round6-joint-review-v1`，来源`integration/review-round6-fixes`。
仅表示已合成待修订，不是通过或部署授权。先读`docs/reports/COORDINATOR-R6F.md`、AGENTS、
原ROUND6-FIXES及自己的R6J提示词。继续原W1–W4，不新开worker/代理。实现由worker完成，
统筹只合成、验收、提供已核验输入与指导；不把普通构建推给统筹。

在各自干净原工作树从本标签建`worker/w<n>-round6-joint`，保留旧分支/产物；有未提交改动先保全。
不要在统筹目录改产品，不reset其他人目录。报告`docs/reports/W<n>-R6J.md`，W2另补AUTH5实测报告。

共同接缝保持ROUND6-FIXES，并明确如下：

| 项 | 唯一共同值/要求 |
| --- | --- |
| Runtime pack PVC | **lab-coder-official/lab-platform-runtime**；W1 PV claimRef与W3默认挂载一致 |
| Runtime pack挂载 | /opt/lab/runtime；terraform/helper/三个provider/terraformrc/manifest/哈希与source_ref完整 |
| 卷所在节点 | lab-control-01；现有control-plane:NoSchedule保留，W3给候选自身准确toleration |
| Coder | 固定官方v2.38.7；Service/容器3000，app=coder兼容标签 |
| 公开origin | https://coder-candidate.lab.internal；默认443规范化后省略 |
| app hostname | *.apps.coder-candidate.lab.internal，无scheme |
| Policy公共/内部 | lab-policy-public:8099 / lab-policy-internal:8100，均lab-policy命名空间 |
| 凭据 | 原生Secret引用，Policy分角色token；无跨namespace直引、无literal marker给二进制 |
| 密码 | 新设/重置必须支持5位；优先独立IdP+官方OIDC实测，不采用直接写Coder密码表的运营方案 |
| disabled | Premium、Scratch、旧工作区自动接管继续关闭 |

已确认通过的前端中文、fixture隔离、nginx布局、官方无scheme wildcard、app标签/helper接线、
精确回滚白名单和原功能测试保持。不要重做资源统计、重写接口、改冻结契约或重拍全部截图。

新的统筹复现：`scripts/review/r6f-candidate-probes.py`。它修正了旧脚本的正/负例与进程超时模型；
旧`r6-candidate-probes.py`只保留历史，其中门户六项仍有效。新脚本中psql认证探针用于证明当前
丢参，不要求具体传参实现；修复可用安全libpq DSN/PGSERVICEFILE/环境等，由统筹核对语义。
不要改统筹用例来凑通过；新实现改变布局/API时报告等价行为与证据，由统筹更新验收程序。

候选输入未齐就blocked；不能留下旧可执行patch、空render或减掉provider要求骗过检查。
真实目标必须经过集成输入核对，不能只检查自家输出。W1和W3读对方PV/挂载，W2对最终合成
Deployment读回image/env/Secret与3000投影，W4用真正nginx和失败的renderer验证。

W2的AUTH5任务已分配但未完成，本轮不再交“需要下一轮验证”的同一段说明；实际推进到
成熟独立IdP的本机证明或带版本/命令/错误的具体阻塞。缺JDK可用户目录解压官方成品，不安装系统包。
只允许随机合成库/测试账号，禁止真实Keycloak/密码/hash/Secret读取写入或直接写现网密码表。

root、集群创建/修改/删除及server dry-run、宿主socket、挂载/NFS/配额、真实备份恢复、镜像导入/
推送、DNS/TLS/Caddy写仍留用户与统筹联合验收。4190、旧emptyDir和另一套lab-portal保持。
