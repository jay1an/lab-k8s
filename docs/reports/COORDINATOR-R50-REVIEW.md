# R50 第一轮 · 2026-12-19

中央 5383b9d2。W1 a28d6aa4、W2 cfc45c4f、W3 844899b3、W4 6983773b 均已提交。相对各自起点的补丁可应用于中央，diff --check 通过。以临时归档组合验收，未合入、发布、创建卷或修改 NAS。无关 W5 与旧前端测试保留。

## 通过项

- W1 三组 Python 测试，包括合成卷观察、加密备份、恢复与异常。未实际运行调度。
- W2 新建临时 PostgreSQL 16，经独立 Unix socket 执行 3 项 store、1 项 httpapi，均通过，无跳过。
- W3 Runtime 定向 Go 测试通过，decision 包没有独立测试。使用 W3 本地 provider 缓存执行 terraform fmt、validate、4 项 mock plan 通过。模拟输入提供了助手尚未输出的字段。
- W4 Go 测试和 test-local.sh 的 13 项 Python 测试通过。隔离 Nextcloud、回环 HTTPS 和本地目录实现了两端读写、另一用户不可见、撤权及回滚。写入后立即读 HTTP 200，显式刷新 0.234 秒。Cloud 线上标签只读检查匹配 app=nextcloud。未实测生产负载、真实 Longhorn 或实际工作区。

## 组合测试阻断

中央运行 bash scripts/review/r50/combine.sh，以四个 HEAD 在临时目录组合。以下 7 个失败断言存在重叠，按接口分工。Python 检查含新约定的 policy_observation 输出和助手字段静态检查，不能替代真实 HTTP 与助手进程联调。

1. W1 的 candidate 要求未来 ready/revoked 夹具，只有 binding、namespace、pending 时抛 exchange record。已生成候选内 enabled 改 false 仍能通过 verify。ready.exchange 不能直接交给 W2 的严格扁平请求体。新增 policy_observation 作为成功输出，不得要求预知 UID 或 handle。
2. W2 lab-policy-helper/main.go 未输出 W3 main.tf 所需的 exchange_ready、exchange_claim、exchange_storage_id、exchange_generation。即便控制面 ready，模板仍无法据此挂载。另需明确关闭开关时既有权限的撤销行为。
3. W3 验证函数只检查已有挂载路径，声明卷却移除实际挂载时 exchangeViolations 未拒绝。DAV 也需验证实际挂载。需核实控制器核对绑定与动态 PV 的准入覆盖。
4. W4 examples/fixture-nc-1 的 Deployment 只有代次注解，Pod 模板缺少 lab.example/exchange-generation 标签。原样送入 W3 的 reviewExchangeDAV 得到 403；仅在内存中补标签后该检查通过。另有同源 Python 清单断言失败。

下一轮见 docs/coordination/workers/r50-exchange-02。缺少真实调度、备份自动化和跨节点验证，不能据隔离测试认定已上线。
