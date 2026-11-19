# R15Q报告验收：Jupyter修复接受，GPU仍有实际缺口

2026-11-19（新加坡）。已读取原W1/W2/W3/W4及用户提供的W5全部追加批次，不使用W5第一批旧结论覆盖最终结论。本轮只有源码/本机合成验证，没有root、现场读写、镜像下载或部署；用户验收workspace未操作。

| worker / 当前提交 | 接受的进展 | 剩余 |
| --- | --- | --- |
| W1 a28288f（代码e5729a7） | 本批CPU镜像身份固定；旧归档+旧REF已拒绝；入口说明已纠正，统筹预检复核一致 | CUDA下载已因401停止，不是仍在后台；无最终CUDA OCI/wheel闭包/构建结果 |
| W2 94786d5（实现7839dca/e35febb/9ba5cb9） | HTTP源时间保存/倒退拒绝通过；增加刷新loop入口、绑定快照字段与公开样例 | 新中央7例失败：库存聚合/失效/预留去重、旧CPU绑定兼容、GPU幂等重放；helper尚未导出GPU字段 |
| W3 b7ca32f（Jupyter0517e41） | Jupyter上游URL/base_url/healthcheck一致；两模式Terraform目标过，Runtime可信GPU约束单元过；cpu-dev profile已到 | 官方Coder真实Jupyter代理/浏览器待现场；GPU helper→Terraform未接，不能宣称端到端 |
| W4 ec42c47（代码7d8395c） | 型号/整卡表单及Request/Grant字段接线；统筹类型检查和原两个新表单用例过，W5真实HTTP body201 | 混卡目录仍可选择，中央负例失败；申请/审批/Grant主要显示type_id，产品名/显存展示尚不完整；未现场发布 |
| W5 用户提供W5-R15Q.md各批 | 旧镜像拒绝、HTTP时间、Jupyter反代拼接及合成链、门户body、Runtime约束QA有价值 | 自建代理鉴权不是官方Coder RBAC证明；没有覆盖新7例及混卡表单，需按小ref补测 |

## 新增实际复现（W2 94786d5）

在git archive的独立QA源码，真实store/HTTP handler加随机回环PG执行；每次finally DROP，只用合成身份。

| fixture场景 | 应有结果 | 当前实际 |
| --- | --- | --- |
| 同节点两张T4、外部已占1张 | available=1 | 2；重复同型号被当mixed，外部分支跳过 |
| T4与未识别的4090混卡 | 不提供该节点精确T4可用容量 | total=1/available=1；先计数且忽略未知型号 |
| 新快照中节点从Ready变NotReady | 对应容量失效/0，保留已有hold | 仍known=true/available=2；只遍历非空totals |
| observed_at已11分钟，发起全新admit | 拒绝新占卡 | allow=true；admit没有观测时效条件 |
| 2卡、外部Pod占1、平台RESERVED占1但无Pod | available=0 | 1；把RESERVED也从外部观测扣除 |
| 0013前CPU绑定，新增显存字段为NULL | CPU绑定仍可读 | LatestBinding scan NULL→int64失败 |
| 相同GPU build/binding重放 | 原revision幂等返回 | CONFLICT；重放SELECT未读gpu_type_id/冻结字段 |

fixture：[store消费者](../../scripts/review/fixtures/r15q-gpu-consumers_test.go.txt)。日志在 `target/review-r15q/policy-probes-final.log`，pending场景最终干净复现在 `pending-hold-final.log`。共7个目标失败（binding测试有2个子场景）。HTTP旧时间中央fixture保持200/409且源时间相等，通过。

新pump还在验证source时间之前单独写external_occupied，随后刷新可能拒绝；修订需把来源校验、外部占用与available放到同一库存事务。此项为源码审查风险，未另跑并发/倒退复现，不冒称已实测。

绑定快照增加是正确方向；但admit响应仍再次读取活目录，重放也未返回完整原快照，需统一以持久化快照为准，不能让目录变化产生不同helper输出。0013尚未进现场，CPU现网未因此受损；不把这组迁移合入CPU发布。

## 已关闭项目与验证边界

- W1默认预检exit0、配对旧归档exit1，未执行ctr；不重算大归档SHA。下载截面7个完整blob约2.16GB/总5.16GB、无运行中的下载器，最后curl401。源码还未刷新短期token、不续传.part，OCI没有写manifest digest blob；交回W1续接，不由统筹额外下载。
- W3 `terraform test -filter=tests/jupyter.tftest.hcl` 2/2；Runtime admission/decision目标Go通过。W5最终批已纠正“路径方案不成立”的早期结论：上游URL自带base path后拼接成立。其8项自建回环代理通过可接受为本机证据，官方实例Cookie/RBAC/真实浏览器仍待现场。此修复代码接受，不要求再重写或改通配DNS。
- W4既有Node实际可用：`/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin`。独立QA副本typecheck通过，表单原2例通过、mixed_card_node=true选项仍enabled负例失败。fixture：[表单消费者](../../scripts/review/fixtures/r15q-gpu-form.test.tsx.txt)。
- W3 Runtime新增可信约束可接受其单元范围；helper response仍不含GPU而W2 admit JSON已有gpu。由W2先补字符串输出小提交，W3按已存在JSON形状先准备映射/目标测试，不等库存泵全部完成。

## 下一步与发送顺序

[R15R五份提示词](../coordination/workers/ROUND15R.md)可同步发送，复用原五人。W1继续下载/构建；W2先CPU兼容/幂等与helper小提交，再修库存；W3先准备helper消费，最终对接只等helper小提交；W4混卡小修与中文硬件展示；W5按具体ref复测。Jupyter进入统筹现场候选队列，不等CUDA/GPU完成；本轮未发布或操作用户workspace，无新增sudo步骤。
