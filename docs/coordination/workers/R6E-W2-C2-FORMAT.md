# 原W2：C2仅剩第二份测试模板格式校正

本项102defd已交付，统筹两份实际fixture的fmt-check均0，正式关闭。下文仅历史，不再执行。

继续原分支`worker/w2-round6-auth-evidence`，当前`8599f2a`，不新worker/分支。
31项正常检查、5项针对性测试、独立正常15项及初始化/删库/500故障注入均已验收通过。
清理与分类不返工。统筹不代修你的源码，只剩以下一处非功能小项：

`auth5_scopes.py:create_version()`写出的`tf/v2/main.tf`，实际`terraform fmt -check`
仍返回3；新增检查跑的是`M.make_template()`生成的`tf/template/main.tf`，它原本就返回0。

只将create_version的内嵌HCL文本按固定Terraform1.17.1格式校正，并让其格式检查覆盖这份
新fixture；不改变模板字段、值、资源或业务流程。检查应在打tar前，不能只格式化已生成的
target文件而不回填源码。不要靠去掉fmt检查、忽略返回码或换旧文件来声称通过。

更新W2-R6E-C2报告，分别列两份fixture的fmt结果。可以从源码提取两段实际HCL到自己的
临时目录执行fmt -check；本次只做格式及相应检查，不需要再次启动Coder/PG、跑31项矩阵、
A/B/C1、49项OIDC或Go/Portal。交准确commit与两份fmt退出0的证据即可。

root/集群/真实库/账号/已有Keycloak/网关/4190均不动。用户已选定下一阶段身份路线，
本格式小项并入R7-W2；候选准备按R7执行，不扩大为现场变更。
