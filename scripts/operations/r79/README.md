# 学生权限和毕业停用

日常操作在[用户与额度](https://coder.lab.apple1ab.site/lab/admin/users)。管理员步骤见[值班手册](../../../docs/operations/RUNBOOK.md#师生账号管理)。本文面向接手 01 后台服务的同学。

[交接演练和运维配置](../../../docs/operations/OPERATOR.md)涵盖离线打包、检查主机与程序版本、核对读取凭据和续期故障。

## 先确认运行情况

在 lab-control-01 的中央目录，用现有运维用户执行。前两项查看目标和日常巡检。第三项需要集群权限。它会核对实际安装包、读取身份目录、验证本机服务和运行记录，并在临时目录生成一份模拟网盘配置。它不领取任务，不分配磁盘，也不以学生身份登录。

```bash
python3 -IB scripts/operations/labctl.py versions
python3 -IB scripts/operations/labctl.py doctor
python3 -IB scripts/operations/r79/consumer.py verify
```

- 学生登录前的选择跟随建号请求 ID。登录后再关联统一登录身份、Coder UUID 和个人盘。核对这三者，不能仅凭重名、显示名或手填网盘路径挂盘。
- [后台巡检](../lab_health/students.py)同时看进程心跳和[学生办理结果汇总](../lab_health/student_delivery.sql)。见[排查步骤](../../../docs/operations/RUNBOOK.md#账号开通一直没有完成)。在隔离账号流程中[模拟缺失回执和停用不完整](../../review/local/student_delivery.py)，确保单个账号未处理时能从总览发现。
- [登记和变更](../../../services/lab-policy/internal/store/student_services.go)把设置与版本写入 Policy。管理员可见的是所选权限和已核对的结果。旧表单、他人账号、管理员自己和已毕业账号的写入会被拒绝。
- [管理员可选用卡方式](../../../services/lab-policy/internal/model/student_access.json)包括常规单卡训练、按次训练、共用一张或两张，以及关闭独立训练。工作区额度、独立训练常规额度、单次审批分别验收，见[权限规则](../../../docs/reports/R81-GPU.md)。旧学生保持原配置。
- [后台服务](worker.py)约每分钟检查一次。一个进程处理一名学生，单轮最多领取 12 次，长任务续租。优先完成已冻结账号的停用。其余到期工作按[领取顺序](../../../services/lab-policy/internal/store/student_jobs.go)处理，毕业检查、刚提交的更改、个人盘准备和重试可适当提前。等待首次登录的旧记录会随等待时间增加逐渐排到前面。指定重试可提前处理，但不能抢走正在执行的任务。运行记录在 `target/r79-operator/queue.json`，只存版本、时间、计数、状态和脱敏的代码位置。发布锁占用时延后处理。看到一次心跳不代表每个学生都已开通，请看具体成员的状态。
- 只选项目目录时，[项目服务](student_projects.py)核对原个人盘和账号，挂载“我的项目”和“训练结果”。同时选择实验盘时复用一个服务。改变模式先撤旧授权、等连接结束，再安装新入口。不会迁移学生文件。详见 [R82 验收](../../../docs/reports/R82-STORAGE.md)。
- [磁盘准备](student_disks.py)校验任务所有者、命名空间、卷标识和保留策略。[网盘入口](student_mounts.py)在同一实验盘上启停，只有选中项目目录时才接入个人盘。个人盘上的训练结果只读。撤回再开通复用原卷。首次日备结果另查 `doctor` 的“日备覆盖”。
- [导师关系](student_cloud.py)从启用的老师中选择。后台用当前目录与网盘的真实身份核对，检测到关系被别处改过时暂停。既有手工账号不批量接管。R79 之前的三个实验盘仍走[原有流程](../r76/README.md)。
- 文件服务使用限本人的证书和挂载，`python3 -IB scripts/operations/labctl.py dav` 核对连接，`python3 -IB scripts/operations/r79/renew_dav.py --plan` 列出到期计划。续期与中断恢复见[证书维护](../../../docs/reports/R84-OPERATIONS.md)。
- [毕业检查](../../../services/lab-policy/internal/store/student_jobs.go)依次核对额度、任务、实际工作区、计算负载和存储任务。同时[检查论文](../../../docs/reports/R80-PAPERS.md)，保留草稿和有效回执归档。待导师处理、退回待补交、等待接收或回执异常均先暂停。检查通过后才冻结新请求，停用统一登录、Coder、网盘，撤下挂载、导师关系和训练授权。后台没有删除个人盘、实验盘、学生文件或论文的路径。停用不等于释放磁盘容量。

### 复查已毕业的测试学生

在 01 仍保留本轮私有回执时，可执行 `python3 -IBu scripts/review/r79/live.py retained`。只核对该测试身份的停用、三处工作区记录、已移除的授权、两块原卷和 NAS 上由验收流程生成的 24 字节标记文件。它不接受其他学号，不重放停用，也不重写原回执。其他试点动作仅适用于当时的受限环境。

用 `python3 -IBu scripts/review/r59/portal.py --user admin --pages studentaccess useredit --widths 390 1360 --strict --no-screens` 从正式页面检查 GPU、导师、磁盘联动及毕业状态。浏览器拦截建号及修改请求，只查看表单和已有测试记录。

## 接口和授权边界

- `GET /api/v2/lab/platform/admin/members` 一次返回成员登记、学生设置与导师候选。`advisors_available=false` 表示未能读到名单，不能据此清空已有导师。导师用服务返回的键选择，姓名与账号只用于显示。
- 学生建号的 `POST /api/v2/lab/platform/admin/members` 可以带 `services`，字段为 `gpus`（交互开发 0、1、2 卡）、`training`（独立任务权限）、`exchange`、`projects` 和 `advisors`（最多 8 个不同的键）。项目目录可单独使用，直接读写原个人盘上的项目，训练结果只读。独立实验盘按需开通。学生未选计算档位时仅可绑定导师。密码只发往专用创建或重置入口，建号重试保留原 `request_id`。
- `POST /api/v2/lab/platform/admin/student-services/{request_id}` 要求平台管理员、当前会话的 CSRF 标记、唯一的 `Idempotency-Key`，以及准确的 `username` 和 `revision`。`save` 传完整 `settings`，`graduate` 另传与账号一致的 `confirm`，`retry` 重新处理原配置。HTTP 202 表示已受理，实际结果看列表中的 `stage`、`settings` 与 `observed`。收到版本冲突时刷新，不要将旧编辑覆盖到新记录。
- `/internal/v1/student-services/` 下的 `claim`、`report`、`projects` 和 `exchange` 只允许专用后台身份。工作项绑定请求、版本和有时限的租约。使用 [代码](student_control.py)内的受控通道，浏览器不持有后台凭据。平台审计可按 `student.save`、`student.graduate`、`student.graduated` 和请求 ID 关联管理员操作与执行结果。

## 按状态排查

| 成员详情 | 排查与恢复 |
| --- | --- |
| 待首次登录门户、学生或导师首次登录网盘 | 请相应本人进入该入口。允许先登录网盘。不要建立同名本地账号 |
| 个人盘准备中 | 核对 Runtime、命名空间、存储任务和原卷状态。不要重复提交建盘 |
| 正在配置、稍后自动重试 | 先看 `consumer.py verify` 和队列的最近记录，再看具体学生的提示。等待上次处理结束或租约过期。网络短时故障会重试 |
| 需要处理 | 对照成员的提示核对身份、导师、同名文件夹或磁盘绑定，处理原因后在原记录点“重试”。保留学生已有文件，不自动覆盖或换盘 |
| 工作区或训练尚未结束 | 停用请求不会替学生结束任务。先由本人保存并停止工作区、完成或取消训练，等资源释放，再由管理员重新确认毕业 |
| 正在停用、停用尚未完成 | 已冻结的账号不重开。检查身份、挂载、卷保留和服务登录的实际回执，对原操作重试。不要改库跳过检查 |
| 已毕业 | 原卷、资料和归档保留，不再提供密码重置、改额度或恢复入口。同名新账号不能继承资料 |

如需核对后台错误，只记录状态、时间、错误代码和源文件位置。`target/r79-operator/` 中的身份回执、服务证书、挂载凭据和绑定文件必须保持私有且可恢复。不要在工单中附加原始文件，也不要为了重试清空目录。若只读检查提示服务版本不对，先核对 01 的实际发布记录和目标提交。

## 升级与回退

退回不支持已开通个人盘的历史版本前，[服务兼容性检查](../r71/service_compatibility.py)会直接查询是否存在办理记录，覆盖全部账号。预检、实际切换和失败后的自动回退都要通过。已毕业学生仍保留资料，记录也在检查范围内。遇到 `keep the enrolled CPU accounts managed` 时，保留当前兼容版本，检查发布状态。不要通过删账号、清空记录或清卷来回退。

[版本清单](../r71/versions.py)分别固定门户、服务端、模板和 `STUDENT_OPERATOR`。更改后台代码时先提交源码，再将后台版本指到已提交的完整 Git 哈希。不要用工作树的未提交改动代替运行包。

1. 在隔离环境执行[账号检查](../../review/README.md)和 `scripts/review/r79/lifecycle.py`。核对建号、首次关联、错误重试、运行中保护及停用。正式试点的验收回执必须保留。旧测试学生已经毕业，不再重复使用。
2. 有变更授权后，用 `python3 -IB scripts/operations/r79/consumer.py prepare` 生成私有版本包。来源是固定提交、既有的包源公钥证书和已验证的网盘程序。校验失败时旧服务仍运行。`install` 先重复校验，只替换原运维用户计划表中的 `lab-student-services-v1` 一行。下一次实际运行后用 `verify` 复查。`disable` 只停止后续领取请求，不能作为撤权或毕业。
3. `verify` 以只读方式核对运行版本、角色目录、两种网盘程序和计算节点上的初始化镜像。门户检查也会调用它。检查前后 Runtime 或定时任务发生变化时，等待发布完成后重新执行。每次更新 Runtime 都要先执行后端的 `check` 与 `stage`，再 `release`。已批准的控制器清单来自[版本表](../r71/versions.py)。新版本与冻结包的四个网盘文件一致时，`stage` 才会写入相应摘要的独立回执。`verify` 只读。
4. `restore` 只允许回到已经核对的 R97 后台包，要求控制器为 R88，数据库兼容且没有进行中的任务。若已更换控制器，先按后端发布路径反向检查。不可直接重装原 R87 包，该包只认 R87 控制器。保留状态目录和旧包。任何权限缺失、回执不符或操作冲突都先排查原因，禁止手填回执。
5. 前端使用 `scripts/operations/r71/portal.py` 的 `build`、`check`、`release`、`verify`。若页面异常，先 `check-rollback`，确认需回退时再 `rollback` 到上一版静态资源。旧页面不提供新的管理动作。保留后台、数据库、原卷和处理队列。
6. 已有学生记录时不要降级到不识别这些记录的后端，不要重放初始化或清除停用回执。模板回退只改变新建工作区的默认选择。保留含两代模板的镜像目录。涉及已授权学生时先确认回退对实验盘可见性的影响，再安排兼容修复。
