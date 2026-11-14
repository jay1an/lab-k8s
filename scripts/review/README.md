# R2 统筹探针

`policy-r2-regressions_test.go.txt` 是在 R2 真实 HTTP/PostgreSQL 测试环境中执行的临时探针源码。保存为 `.txt` 避免把已知失败的历史证据自动编译进服务。

复现位置为 `services/lab-policy/internal/httpapi/`，使用该目录 R2 测试中的 `newEnv`、`readyHome` 等辅助代码；设置独立测试 PostgreSQL DSN 后，可临时复制为 Go 测试文件并只运行 `TestCoordinatorR2`。不要连接现网数据库。已确认 Cookie、未知绑定、绑定重试、超额四项失败，输出见统筹报告。

`TestCoordinatorR2ExactQuotaDecision` 当时通过，但未注册可信 binding，且 R2 Allow 字段错误掩盖了拒绝原因，因此不是可靠的额度正确性证明。W2 将它转为正式回归时，必须先通过 admit+binding，核验非空约束和账本，补重复准入不会再扣同一预留的断言；不能原封不动保留其成功条件。

这些探针只覆盖已经发现的问题，不是完整验收套件。R3 应将修复后的正式回归写回服务测试，并验证冻结公共 DTO、CSRF、生命周期与真实跨服务流程。

## R3 增补证据

`policy-r3-regressions_test.go.txt` 用于 Lab Policy 的 httpapi_test 包，`runtime-r3-regressions_test.go.txt` 用于 Runtime 的 controller 包。临时复制为测试文件后，分别运行 TestCoordinatorR3；仍只连接隔离测试 PostgreSQL。原文件保存统筹执行时的状态，不自动编译进正常套件。

策略源码含一个公开响应导出辅助测试，需设置 COORDINATOR_R3_EXPORT 到自己的 target JSON 路径；它不是失败回归，转正式测试时不要保留对该环境变量的强依赖。其余七项失败与一个合法 CPU 成功覆盖见 COORDINATOR-R3.md。Runtime 探针复现 false 释放确认丢失 UID 与未带对象 fencing。

W1 负责把 Home 队列/回执探针转为自己的新 storage 测试；W2 负责策略/账本证据链；W3 负责 Runtime 回归。不要只把探针改成断言当前错误行为，也不要复制全部源码造成共用 helper 重名。语义以 contracts/R4-EVIDENCE.md 为准。

## 当前可重复联调（R4 集成）

R2/R3 的 `.txt` 是历史证据，接口签名已演进，不保证直接复制到当前源码可编译。当前正式回归在各服务测试中；运行 `LAB_REVIEW_RUNTIME=1 sh services/lab-storage/scripts/w2-integration.sh` 可复验真实 Policy/PG/helper/Runner/Runtime 的本机链路。脚本只用新建随机测试库和私有临时目录；Coder/Kube/内核配额明确是 fake，不能据此声称真实集群通过。

`run-storage-fixture.py` 只供该受控测试调用，不是生产执行入口。模板行为检查在 `deploy/coder-pilot/workspace/tests/gate.tftest.hcl`，使用三个 mock provider，无需也不会访问集群。结果与限制见 COORDINATOR-R4.md。
