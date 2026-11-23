# R20B：维护包禁止执行，原 W3 接手执行链路

已读取 W5-R20B、W1 `946bc1a` 与真实包源码。确认 dry-run 提示后没有 return，Real 命令仍会调用；backup 捕获并丢弃二进制输出、验证靠不存在的标记；计划仍旧且生成器不识别现场 observations 列表；诊断相对路径/安全标记未同步。

统筹额外以 monkeypatch 拦截 Real.run，从最终包入口不带 execute/simulate 运行 backup：仍进入真实 runner 并提交 ssh tar 命令。所有调用均拦截，外部执行数 0，无 root/SSH/盘操作。

还确认维护入口 precheck 仅看消费者，未核对实际主机/挂载 UUID；后续离线动作却固定操作本地 `/data` 和 `/dev/sdb1`。新入口每个写阶段必须核实真实绑定，不能只信 `--node`。现源码 helper state 确实输出 accounting/enforcement 两键，W5 #9 不列为当前已证明的不兼容，保留稳健性改进。

原 W3 按 `R20C-W3-maintenance-takeover.md` 接手具体入口及计划/包一致性；W1 暂停，原 W5 在新包完成后增量复验，不新增 worker。旧 R20B 包保留审计但不得执行。现场 R19 事实不变，没有新写入授权或现场改动。
