# R2 统筹探针

`policy-r2-regressions_test.go.txt` 是在 R2 真实 HTTP/PostgreSQL 测试环境中执行的临时探针源码。保存为 `.txt` 避免把已知失败的历史证据自动编译进服务。

复现位置为 `services/lab-policy/internal/httpapi/`，使用该目录 R2 测试中的 `newEnv`、`readyHome` 等辅助代码；设置独立测试 PostgreSQL DSN 后，可临时复制为 Go 测试文件并只运行 `TestCoordinatorR2`。不要连接现网数据库。已确认 Cookie、未知绑定、绑定重试、超额四项失败，输出见统筹报告。

`TestCoordinatorR2ExactQuotaDecision` 当时通过，但未注册可信 binding，且 R2 Allow 字段错误掩盖了拒绝原因，因此不是可靠的额度正确性证明。W2 将它转为正式回归时，必须先通过 admit+binding，核验非空约束和账本，补重复准入不会再扣同一预留的断言；不能原封不动保留其成功条件。

这些探针只覆盖已经发现的问题，不是完整验收套件。R3 应将修复后的正式回归写回服务测试，并验证冻结公共 DTO、CSRF、生命周期与真实跨服务流程。
